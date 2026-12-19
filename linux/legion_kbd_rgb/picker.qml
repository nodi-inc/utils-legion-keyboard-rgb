import QtQuick
import org.kde.layershell as LayerShell
import LegionKbdRgb

// Covers the screen so that a click outside the panel closes it.
Window {
    id: root
    width: Screen.width; height: Screen.height
    color: "transparent"
    visible: false
    flags: Qt.FramelessWindowHint
    LayerShell.Window.scope: "legion-kbd-rgb-picker"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorBottom
                               | LayerShell.Window.AnchorLeft | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityExclusive
    LayerShell.Window.wantsToBeOnActiveScreen: true
    MouseArea { anchors.fill: parent; onPressed: wheel.accept() }
    // Size: SIZE in picker.py.
    Wheel { id: wheel; objectName: "wheel"; width: 320; height: 464; anchors.centerIn: parent; focus: true }
}
