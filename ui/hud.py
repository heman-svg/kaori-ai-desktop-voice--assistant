from PyQt6.QtWidgets import QWidget, QApplication, QLineEdit, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt, QTimer, QPoint, pyqtSignal, QRect, QPointF
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush, QPixmap, QTransform
import sys
import os
import math

class OrbWidget(QWidget):
    state_changed = pyqtSignal(str)
    command_entered = pyqtSignal(str)
    partial_transcription = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(300, 450)
        
        self.state = "idle" 
        self.state_changed.connect(self.set_state)
        
        self.ui_dir = os.path.dirname(__file__)
        self.load_images()

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(50, 300, 50, 10)

        # ── Live transcription label ───────────────────────────────────
        self.transcript_label = QLabel(self)
        self.transcript_label.setWordWrap(True)
        self.transcript_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.transcript_label.setStyleSheet("""
            QLabel {
                background-color: rgba(255, 182, 193, 160);
                color: #ffffff;
                border: 1px solid rgba(255, 105, 180, 120);
                border-radius: 12px;
                padding: 6px 10px;
                font-family: 'Segoe UI';
                font-size: 12px;
                font-style: italic;
            }
        """)
        self.transcript_label.hide()
        self.layout.addWidget(self.transcript_label)
        self.partial_transcription.connect(self._on_partial_transcription)

        # ── Text input field ───────────────────────────────────────────
        self.input_field = QLineEdit(self)
        self.input_field.setPlaceholderText("Message Kaori...")
        self.input_field.setStyleSheet("""
            QLineEdit {
                background-color: rgba(255, 255, 255, 200);
                color: #ff69b4;
                border: 2px solid #ffb6c1;
                border-radius: 15px;
                padding: 8px;
                font-family: 'Segoe UI';
                font-weight: bold;
                font-size: 14px;
            }
        """)
        self.input_field.returnPressed.connect(self.on_text_entered)
        self.layout.addWidget(self.input_field)
        self.input_field.hide()
        
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_animation)
        self.timer.start(16) # ~60 FPS
        
        self.bob_offset = 0.0
        self.scale_factor = 1.0
        self.angle = 0.0
        self.time_counter = 0.0
        self.drag_pos = QPoint()

    def load_images(self):
        self.chibi_pixmap = self._load_pixmap('kaori_chibi.png', 220)
        self.listening_pixmap = self._load_pixmap('kaori_listening.png', 220)
        self.speaking_pixmap = self._load_pixmap('kaori_speaking.png', 220)

    def _load_pixmap(self, filename, size):
        path = os.path.join(self.ui_dir, filename)
        if os.path.exists(path):
            return QPixmap(path).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return None

    def set_state(self, new_state):
        self.state = new_state
        self.update()

    def show_input_always(self):
        """Keep the text box visible permanently (used when no mic is present)."""
        self.input_field.show()
        self._always_show_input = True

    def _on_partial_transcription(self, text: str):
        """Slot: update the live transcription label.

        Called from a background thread via the ``partial_transcription``
        signal (which is thread-safe in Qt).  An empty string hides the
        label.
        """
        if text:
            self.transcript_label.setText(f'🎙️ {text}')
            self.transcript_label.show()
        else:
            self.transcript_label.setText('')
            self.transcript_label.hide()

    def on_text_entered(self):
        text = self.input_field.text()
        if text:
            self.command_entered.emit(text)
            self.input_field.clear()
            self.input_field.hide()

    def update_animation(self):
        self.time_counter += 0.03
        
        # Friendly bobbing & breathing
        self.bob_offset = math.sin(self.time_counter) * 12.0
        
        if self.state == "idle":
            self.scale_factor = 1.0 + math.sin(self.time_counter * 0.4) * 0.03
            self.angle = math.sin(self.time_counter * 0.2) * 2.0
        elif self.state == "listening":
            self.scale_factor = 1.05 + math.sin(self.time_counter * 1.5) * 0.05
            self.bob_offset = math.sin(self.time_counter * 1.5) * 18.0
            self.angle = math.sin(self.time_counter * 4.0) * 1.0
        elif self.state == "thinking":
            self.angle = math.sin(self.time_counter * 5.0) * 4.0
            self.scale_factor = 1.0 + math.sin(self.time_counter * 2.0) * 0.02
        elif self.state == "speaking":
            self.scale_factor = 1.0 + abs(math.sin(self.time_counter * 3.0)) * 0.1
            self.bob_offset = math.sin(self.time_counter * 3.0) * 15.0
            self.angle = math.sin(self.time_counter * 1.5) * 4.0
        
        self.update()

    def paintEvent(self, event):
        if self.state == "listening":
            pixmap = self.listening_pixmap
        elif self.state == "speaking":
            pixmap = self.speaking_pixmap
        else:
            pixmap = self.chibi_pixmap
            
        if not pixmap: return
            
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        
        center_x, center_y = 150, 180 + self.bob_offset
        
        # Draw Character
        painter.translate(center_x, center_y)
        painter.rotate(self.angle)
        painter.scale(self.scale_factor, self.scale_factor)
        
        pix_rect = pixmap.rect()
        painter.drawPixmap(-pix_rect.width() // 2, -pix_rect.height() // 2, pixmap)

    def enterEvent(self, event):
        self.input_field.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.input_field.hasFocus() and not getattr(self, '_always_show_input', False):
            self.input_field.hide()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_pos)
            event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    hud = OrbWidget()
    hud.show()
    sys.exit(app.exec())