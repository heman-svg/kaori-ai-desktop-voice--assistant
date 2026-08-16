from PyQt6.QtWidgets import QSystemTrayIcon, QMenu
from PyQt6.QtGui import QIcon, QAction
import sys

class JarvisTray(QSystemTrayIcon):
    def __init__(self, icon_path, parent=None):
        super().__init__(parent)
        self.setIcon(QIcon(icon_path))
        self.setToolTip("Jarvis Personal Assistant")
        
        self.menu = QMenu()
        
        self.settings_action = QAction("Settings")
        self.menu.addAction(self.settings_action)
        
        self.menu.addSeparator()
        
        self.exit_action = QAction("Exit")
        self.exit_action.triggered.connect(sys.exit)
        self.menu.addAction(self.exit_action)
        
        self.setContextMenu(self.menu)
        self.show()
