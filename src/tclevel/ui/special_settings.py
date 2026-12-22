"""Named, lossless controls for component-specific native settings."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QFormLayout, QLabel, QLineEdit, QSizePolicy, QVBoxLayout, QWidget

from ..codec import Component
from .property_controls import ChoiceComboBox, IntegerLineEdit


SUPPORTED_KINDS = frozenset({46, 101, 93, 79, 81})
UINT64_MASK = (1 << 64) - 1


class SpecialSettingsEditor(QWidget):
    edited = Signal()
    commit_requested = Signal()
    component_kinds = SUPPORTED_KINDS

    def __init__(self, parent=None):
        super().__init__(parent)
        self.loading = False
        self.original = []
        self.kind = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.named = QWidget()
        self.form = QFormLayout(self.named)
        self.form.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.named)

        self.constant_value = QLineEdit()
        self.constant_value.setAccessibleName('常量值')
        self.constant_value.setToolTip(
            '输入十进制或 0x 十六进制整数，范围为 0–18446744073709551615。'
            '也可输入有符号 64 位负数，将按二进制补码保存。')
        self.form.addRow('常量值', self.constant_value)

        self.shift_amount = IntegerLineEdit(-64, 64, '固定位移量')
        self.shift_amount.setAccessibleName('固定位移量')
        self.shift_amount.setToolTip(
            '输入 -64–64 的整数：正数向右移位，负数向左移位。'
            '原文件中超出此范围的值在未修改时保留。')
        self.form.addRow('固定位移量', self.shift_amount)

        self.location_mode = QCheckBox('兼容旧键盘设置')
        self.location_mode.setAccessibleName('旧版物理键位标志')
        self.location_mode.setToolTip('仅用于保留旧电路的物理键位标志。新版事件类型由电路中的设置引脚控制。')
        self.form.addRow('旧版兼容', self.location_mode)

        self.label_direction = ChoiceComboBox()
        self.label_direction.setAccessibleName('标签方向')
        self.label_direction.setSizeAdjustPolicy(ChoiceComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.label_direction.setMinimumContentsLength(6)
        self.label_direction.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for direction, name in enumerate(('向右', '向下', '向左', '向上')):
            self.label_direction.addItem(name, direction)
        self.form.addRow('标签方向', self.label_direction)

        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)

        for control in (self.constant_value, self.shift_amount):
            control.textEdited.connect(self.input_edited)
            control.editingFinished.connect(self.request_commit)
        self.location_mode.toggled.connect(self.named_committed)
        self.label_direction.currentIndexChanged.connect(self.named_committed)
        self.load(Component())

    def load(self, component: Component):
        self.loading = True
        try:
            self.kind = component.kind
            self.original = list(component.settings)
            default = 2 if self.kind == 79 else 0
            raw = self.original[0] if self.original else default
            self.constant_value.setText(str(raw) if self.kind == 46 else '')
            signed = raw if raw < (1 << 63) else raw - (1 << 64)
            self.shift_amount.setText(str(signed) if self.kind == 101 else '')
            self.location_mode.setChecked(bool(raw) if self.kind == 93 else False)

            while self.label_direction.count() > 4:
                self.label_direction.removeItem(4)
            direction = raw if self.kind in (79, 81) else 0
            if direction not in (0, 1, 2, 3):
                # QVariant integer lookups can overflow for native uint64 values.
                self.label_direction.addItem(f'未知方向（原值 {direction}）', str(direction))
                self.label_direction.setToolTip(f'保留原始方向值：{direction}；选择一个方向后会替换它。')
                index = self.label_direction.count() - 1
            else:
                self.label_direction.setToolTip('只改变引脚标签的位置，不改变信号方向。')
                index = direction
            self.label_direction.setCurrentIndex(index)

            self.initial = (
                self.constant_value.text(), self.shift_amount.text(),
                self.location_mode.isChecked(), int(self.label_direction.currentData()))
            self.form.setRowVisible(self.constant_value, self.kind == 46)
            self.form.setRowVisible(self.shift_amount, self.kind == 101)
            self.form.setRowVisible(self.location_mode, self.kind == 93)
            self.form.setRowVisible(self.label_direction, self.kind in (79, 81))
            self.feedback.clear()
        finally:
            self.loading = False

    def value(self) -> list:
        values = list(self.original)
        changed = False
        parameter = 0
        if self.kind == 46:
            text = self.constant_value.text()
            changed = text != self.initial[0]
            if changed:
                message = '常量值请输入无符号 64 位整数，或有符号 64 位负数（支持 0x 十六进制）。'
                stripped = text.strip()
                try:
                    base = 16 if stripped.lstrip('+-').lower().startswith('0x') else 10
                    parameter = int(stripped, base)
                except ValueError as error:
                    raise ValueError(message) from error
                if not -(1 << 63) <= parameter <= UINT64_MASK:
                    raise ValueError(message)
                parameter &= UINT64_MASK
        elif self.kind == 101:
            changed = self.shift_amount.text() != self.initial[1]
            if changed:
                parameter = self.shift_amount.value() & UINT64_MASK
        elif self.kind == 93:
            parameter = int(self.location_mode.isChecked())
            changed = bool(parameter) != self.initial[2]
        elif self.kind in (79, 81):
            parameter = int(self.label_direction.currentData())
            changed = parameter != self.initial[3]
        if changed:
            if values:
                values[0] = parameter
            else:
                values.append(parameter)
        return values

    def numeric_text(self) -> str | None:
        """Return a native ASCII expression only when a numeric field changed."""
        if self.kind == 46:
            text, initial = self.constant_value.text(), self.initial[0]
        elif self.kind == 101:
            text, initial = self.shift_amount.text(), self.initial[1]
        else:
            return None
        if text == initial:
            return None
        parameter = self.value()[0]
        if self.kind == 101 and parameter >= (1 << 63):
            parameter -= (1 << 64)
        return str(parameter)

    def snapshot(self) -> tuple:
        try:
            values = tuple(self.value())
            text = self.numeric_text()
            if text is not None:
                return ('numeric', self.kind, values, text)
            return values
        except ValueError:
            return ('invalid', self.kind, self.constant_value.text(), self.shift_amount.text())

    def input_edited(self, *_):
        if self.loading:
            return
        try:
            self.value()
            self.feedback.clear()
        except ValueError as error:
            self.feedback.setText(str(error))
        self.edited.emit()

    def request_commit(self):
        if self.loading:
            return
        # Focus changes may finish a numeric edit after its component was hidden.
        sender = self.sender()
        if sender is self.constant_value and self.kind != 46:
            return
        if sender is self.shift_amount and self.kind != 101:
            return
        self.commit_requested.emit()

    def named_committed(self, *_):
        if self.loading:
            return
        self.input_edited()
        self.request_commit()
