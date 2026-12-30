"""手动确认最终样例。复制和填入只是编辑起点，不代表用户已发送。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout,
)

from core.reply_preferences import MIN_SAMPLES, SCENES, describe


class PreferenceDialog(QDialog):
    def __init__(self, book, owner, kind, candidates, action, valid, parent=None):
        super().__init__(parent)
        self.book, self.owner, self.kind, self.valid = book, owner, kind, valid
        self.candidates = list(candidates)
        self.setWindowTitle("回复偏好")
        self.resize(510, 520)
        self.setStyleSheet(
            "QDialog {background:#f3f6f4;} QLabel {color:#23382c;}"
            "QLineEdit, QPlainTextEdit, QComboBox, QPushButton {background:white; padding:6px;"
            "border:1px solid #d3ded7; border-radius:6px;}"
            "QPushButton#confirm:enabled {background:#087a45;color:white;}"
            "QPushButton:disabled {color:#8a9891;}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(9)
        title = QLabel()
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title.setText(" · ".join(v for v in (*owner[1:], SCENES.get(kind, "当前场景不学习")) if v)
                      if owner else "请打开当前私聊或在群聊中明确选择一位成员。")
        root.addWidget(title)
        hint = QLabel(f"默认暂停。只学习主动确认的最终版本，复制和填入均不计入。"
                      f"同一对象、同一场景满 {MIN_SAMPLES} 条后，起草模型会收到数字统计和固定语气词。"
                      "本功能不另存样例原文。切换会话或成员后需重新开启。")
        hint.setWordWrap(True)
        root.addWidget(hint)
        row = QHBoxLayout()
        self.alias = QLineEdit()
        self.alias.setPlaceholderText("同名时填区分名，再次开启请填相同名称")
        self.alias.setMaxLength(48)
        if self._active():
            self.alias.setText(book.alias)
        row.addWidget(self.alias, 1)
        self.toggle = QPushButton()
        self.toggle.clicked.connect(self._toggle)
        self.toggle.setAutoDefault(False)
        row.addWidget(self.toggle)
        root.addLayout(row)
        self.stats = QPlainTextEdit()
        self.stats.setReadOnly(True)
        self.stats.setAccessibleName("本地风格统计")
        root.addWidget(self.stats)
        self.source = QComboBox()
        self.source.addItem("自己填写最终采用的回复")
        for i in range(len(candidates)):
            note = f"（已{action[0]}，未确认）" if action and action[1] == i else ""
            self.source.addItem(f"从第 {i + 1} 条候选开始修改{note}")
        self.source.currentIndexChanged.connect(self._choose)
        root.addWidget(self.source)
        self.sample = QPlainTextEdit()
        self.sample.setPlaceholderText("请填入你确认采用的最终文字，可先修改候选。不操作微信。")
        self.sample.setAccessibleName("确认采用的最终文字")
        root.addWidget(self.sample)
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        actions = QHBoxLayout()
        self.reset = QPushButton("重置当前")
        self.clear = QPushButton("重置全部")
        self.confirm = QPushButton("确认采用并学习")
        self.confirm.setObjectName("confirm")
        for button, callback in ((self.reset, lambda: self._reset(False)), (self.clear, lambda: self._reset(True)),
                                 (self.confirm, self._confirm), (QPushButton("关闭"), self.reject)):
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            actions.addWidget(button)
        root.addLayout(actions)
        self.alias.textChanged.connect(self._refresh)
        self._refresh()

    def _active(self):
        return bool(self.owner and self.book.active == self.owner)

    def _refresh(self):
        active = self._active()
        self.toggle.setText("暂停学习" if active else "开启学习")
        self.toggle.setEnabled(bool(self.owner))
        self.alias.setEnabled(bool(self.owner) and not active)
        self.reset.setEnabled(bool(self.owner))
        for control in (self.source, self.sample, self.confirm):
            control.setEnabled(bool(active and self.kind))
        self.status.setText("已开启，仅当前对象有效。" if active else "已暂停，不读取偏好参与起草。")
        try:
            rows = self.book.stats(self.owner, self.alias.text()) if self.owner else {}
            self.stats.setPlainText("\n".join(f"{SCENES[k]} · {describe(v)}" for k, v in rows.items())
                                    or "尚无已确认样例")
        except (OSError, ValueError):
            self.stats.setPlainText("统计文件不可读，未覆盖原有数据。")

    def _choose(self, index):
        self.sample.setPlainText(self.candidates[index - 1] if index > 0 else "")

    def _toggle(self):
        if self._active():
            self.book.pause()
        elif self.valid():
            self.book.resume(self.owner, self.alias.text())
        else:
            self.status.setText("会话或消息已变化，请重新打开。")
            return
        self._refresh()

    def _confirm(self):
        if not self.valid():
            self.status.setText("对象或消息已变化，本次未学习。")
            return
        try:
            self.book.confirm(self.owner, self.kind, self.sample.toPlainText())
        except (OSError, ValueError):
            self.status.setText("未能学习，请核对样例（1 至 500 字）和本地统计文件。")
            return
        self.sample.clear()
        self.source.setCurrentIndex(0)
        self._refresh()
        self.status.setText("已更新统计，下一次起草时生效。本次操作没有发送消息。")

    def _reset(self, all_groups):
        prompt = "删除所有对象的偏好统计？" if all_groups else "删除当前对象和区分名的偏好统计？"
        if QMessageBox.question(self, "重置回复偏好", prompt, QMessageBox.Yes | QMessageBox.Cancel,
                                QMessageBox.Cancel) != QMessageBox.Yes:
            return
        try:
            if all_groups:
                self.book.reset_all()
            else:
                self.book.reset(self.owner, self.alias.text())
            self.sample.clear()
            self.source.setCurrentIndex(0)
            self._refresh()
        except (OSError, ValueError):
            self.status.setText("无法重置，请检查本地统计文件。")
