import QtQuick
import org.kde.layershell as LayerShell
import LegionKbdRgb

// Size: W x MAX_H in osd.py.
Window {
    width: 440; height: 242
    color: "transparent"
    visible: false
    flags: Qt.FramelessWindowHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
    LayerShell.Window.scope: "legion-kbd-rgb"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorBottom
    LayerShell.Window.margins.bottom: 32
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    LayerShell.Window.activateOnShow: false
    LayerShell.Window.wantsToBeOnActiveScreen: true
    Panel { objectName: "panel"; anchors.fill: parent }
}
