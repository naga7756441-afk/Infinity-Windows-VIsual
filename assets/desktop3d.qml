// Infinity 3D Desktop — окна как панели в 3D-комнате.
import QtQuick
import QtQuick.Controls
import QtQuick3D
import QtQuick3D.Helpers

Item {
    id: root
    width: 1920; height: 1080
    focus: true

    property int dragIndex: -1
    property var dragStart
    property point pressPos
    property var lastClick: 0

    ListModel { id: panels }

    Connections {
        target: bridge
        function onPanelsReady(list) {
            panels.clear()
            for (var i = 0; i < list.length; i++) panels.append(list[i])
        }
        function onRefreshed(hwnd, rev) {
            for (var i = 0; i < panels.count; i++)
                if (panels.get(i).hwnd === hwnd) panels.setProperty(i, "rev", rev)
        }
    }

    View3D {
        id: view
        anchors.fill: parent
        environment: SceneEnvironment {
            clearColor: bridge.skyColor
            backgroundMode: SceneEnvironment.Color
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
            fog: Fog {
                enabled: bridge.fog
                color: bridge.skyColor
                depthEnabled: true
                depthNear: 900
                depthFar: 4200
            }
        }

        PerspectiveCamera {
            id: cam
            position: Qt.vector3d(0, 170, 760)
            clipFar: 20000
            fieldOfView: 62
        }

        DirectionalLight {
            eulerRotation.x: -40
            eulerRotation.y: -30
            brightness: bridge.sunPower
            ambientColor: Qt.rgba(0.18, 0.18, 0.24, 1)
            castsShadow: true
            shadowFactor: 40
        }
        PointLight {
            position: Qt.vector3d(-700, 420, 200)
            color: bridge.lightColor
            brightness: bridge.lightPower
            quadraticFade: 0.0000035
        }
        PointLight {
            position: Qt.vector3d(700, 420, -600)
            color: bridge.lightColor2
            brightness: bridge.lightPower
            quadraticFade: 0.0000035
        }

        // пол с сеткой
        Model {
            source: "#Rectangle"
            y: 0
            eulerRotation.x: -90
            scale: Qt.vector3d(120, 120, 1)
            receivesShadows: true
            pickable: false
            materials: PrincipledMaterial {
                baseColor: bridge.floorColor
                baseColorMap: Texture {
                    source: "image://win/grid?" + bridge.floorColor
                    scaleU: 60; scaleV: 60
                    tilingModeHorizontal: Texture.Repeat
                    tilingModeVertical: Texture.Repeat
                }
                roughness: 0.32
                metalness: 0.25
            }
        }

        Repeater3D {
            model: panels
            delegate: Node {
                id: pnode
                position: Qt.vector3d(model.x, model.y, model.z)
                eulerRotation.y: model.ry
                // рамка-подставка
                Model {
                    source: "#Cube"
                    position: Qt.vector3d(0, 0, -4)
                    scale: Qt.vector3d(model.w / 100 + 0.08, model.h / 100 + 0.08, 0.05)
                    castsShadows: true
                    pickable: false
                    materials: PrincipledMaterial { baseColor: bridge.frameColor; metalness: 0.7; roughness: 0.28 }
                }
                // само окно (живой снимок)
                Model {
                    objectName: "panel"
                    property int idx: index
                    source: "#Rectangle"
                    scale: Qt.vector3d(model.w / 100, model.h / 100, 1)
                    pickable: true
                    materials: PrincipledMaterial {
                        lighting: PrincipledMaterial.NoLighting
                        baseColorMap: Texture { source: "image://win/" + model.hwnd + "?r=" + model.rev }
                    }
                }
                // ножка
                Model {
                    source: "#Cylinder"
                    position: Qt.vector3d(0, -model.y / 2 - model.h / 4, -8)
                    scale: Qt.vector3d(0.06, Math.max(0.01, (model.y - model.h / 2) / 100), 0.06)
                    castsShadows: true
                    pickable: false
                    materials: PrincipledMaterial { baseColor: bridge.frameColor; metalness: 0.8; roughness: 0.3 }
                }
                // подпись
                Node {
                    y: model.h / 2 + 26
                    Text {
                        x: -width / 2
                        y: -height / 2
                        text: model.title
                        color: "white"
                        font.pixelSize: 20
                        font.bold: true
                        style: Text.Outline
                        styleColor: "#80000000"
                    }
                }
            }
        }
    }

    // ЛКМ — двигать окно, колесо — ближе/дальше, двойной клик — открыть
    MouseArea {
        id: mouse
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        onPressed: function (e) {
            root.forceActiveFocus()
            root.pressPos = Qt.point(e.x, e.y)
            var hit = view.pick(e.x, e.y)
            if (hit.objectHit && hit.objectHit.objectName === "panel") {
                root.dragIndex = hit.objectHit.idx
                var p = panels.get(root.dragIndex)
                root.dragStart = Qt.vector3d(p.x, p.y, p.z)
            } else {
                root.dragIndex = -1
            }
        }
        onPositionChanged: function (e) {
            if (root.dragIndex < 0) return
            var p = root.dragStart
            var dist = cam.position.minus(p).length()
            var f = dist * 0.0011
            var dx = (e.x - root.pressPos.x) * f
            var dy = (e.y - root.pressPos.y) * f
            var np = p.plus(cam.right.times(dx)).minus(cam.up.times(dy))
            if (np.y < 120) np.y = 120
            panels.setProperty(root.dragIndex, "x", np.x)
            panels.setProperty(root.dragIndex, "y", np.y)
            panels.setProperty(root.dragIndex, "z", np.z)
            // окно поворачивается к камере
            var ang = Math.atan2(cam.position.x - np.x, cam.position.z - np.z) * 180 / Math.PI
            panels.setProperty(root.dragIndex, "ry", ang)
        }
        onReleased: function (e) {
            if (root.dragIndex >= 0) {
                var p = panels.get(root.dragIndex)
                bridge.panelMoved(p.hwnd, p.x, p.y, p.z, p.ry)
            }
            root.dragIndex = -1
        }
        onDoubleClicked: function (e) {
            var hit = view.pick(e.x, e.y)
            if (hit.objectHit && hit.objectHit.objectName === "panel")
                bridge.activate(panels.get(hit.objectHit.idx).hwnd)
        }
        onWheel: function (w) {
            var hit = view.pick(w.x, w.y)
            var step = w.angleDelta.y > 0 ? 60 : -60
            if (hit.objectHit && hit.objectHit.objectName === "panel") {
                var i = hit.objectHit.idx
                var p = panels.get(i)
                var dir = cam.position.minus(Qt.vector3d(p.x, p.y, p.z)).normalized()
                var np = Qt.vector3d(p.x, p.y, p.z).plus(dir.times(step))
                panels.setProperty(i, "x", np.x); panels.setProperty(i, "z", np.z)
                bridge.panelMoved(p.hwnd, np.x, p.y, np.z, p.ry)
            } else {
                cam.position = cam.position.plus(cam.forward.times(step * 2))
            }
        }
    }

    // WASD — ходить, ПКМ — смотреть, R/F — вверх/вниз, Shift — быстрее
    WasdController {
        controlledObject: cam
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        speed: 2.2
        shiftSpeed: 6
        xInvert: false
        yInvert: false
    }

    Keys.onPressed: function (e) {
        if (e.key === Qt.Key_Escape) { bridge.exit(); e.accepted = true }
        else if (e.key === Qt.Key_E || e.key === Qt.Key_Return) {
            var hit = view.pick(root.width / 2, root.height / 2)
            if (hit.objectHit && hit.objectHit.objectName === "panel")
                bridge.activate(panels.get(hit.objectHit.idx).hwnd)
            e.accepted = true
        } else if (e.key === Qt.Key_Tab) { settingsPanel.visible = !settingsPanel.visible; e.accepted = true }
        else if (e.key === Qt.Key_Home) { cam.position = Qt.vector3d(0, 170, 760); cam.eulerRotation = Qt.vector3d(0, 0, 0) }
    }

    // прицел
    Rectangle { width: 6; height: 6; radius: 3; color: "#cceeff"; opacity: 0.7; anchors.centerIn: parent }

    // подсказка
    Rectangle {
        anchors { left: parent.left; top: parent.top; margins: 20 }
        width: hint.implicitWidth + 28; height: hint.implicitHeight + 20
        radius: 12; color: "#aa101018"; border.color: "#33ffffff"
        Text {
            id: hint
            anchors.centerIn: parent
            color: "#e6e6f5"; font.pixelSize: 13; lineHeight: 1.3
            text: bridge.hintText
        }
    }

    // настройки цвета и света (Tab)
    Rectangle {
        id: settingsPanel
        anchors { right: parent.right; top: parent.top; margins: 20 }
        width: 290; height: col.implicitHeight + 28
        radius: 14; color: "#cc101018"; border.color: "#33ffffff"
        Column {
            id: col
            anchors { fill: parent; margins: 14 }
            spacing: 10
            Text { text: bridge.tr_light; color: "white"; font.pixelSize: 15; font.bold: true }
            Repeater {
                model: [ ["lightColor", bridge.tr_color1], ["lightColor2", bridge.tr_color2],
                         ["skyColor", bridge.tr_sky], ["floorColor", bridge.tr_floor], ["frameColor", bridge.tr_frame] ]
                delegate: Row {
                    id: swRow
                    spacing: 8
                    property string role: modelData[0]
                    Text { text: modelData[1]; color: "#cfcfe0"; width: 110; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                    Repeater {
                        model: ["#ffffff", "#5ff8ff", "#8c7bff", "#ff6bd5", "#ff9f43", "#4de08f", "#1b1b26", "#0b0b10"]
                        delegate: Rectangle {
                            width: 18; height: 18; radius: 9; color: modelData
                            property bool picked: Qt.colorEqual(bridge[swRow.role], modelData)
                            border.color: picked ? "white" : "#55ffffff"
                            border.width: picked ? 2 : 1
                            MouseArea { anchors.fill: parent; onClicked: bridge.setColor(swRow.role, modelData) }
                        }
                    }
                }
            }
            Text { text: bridge.tr_power; color: "#cfcfe0"; font.pixelSize: 12 }
            Slider { width: 260; from: 0; to: 10; value: bridge.lightPower; onMoved: bridge.setPower(value) }
            Text { text: bridge.tr_sun; color: "#cfcfe0"; font.pixelSize: 12 }
            Slider { width: 260; from: 0; to: 3; value: bridge.sunPower; onMoved: bridge.setSun(value) }
            CheckBox {
                text: bridge.tr_fog; checked: bridge.fog; onToggled: bridge.setFog(checked)
                contentItem: Text { text: parent.text; color: "#cfcfe0"; leftPadding: parent.indicator.width + 6; verticalAlignment: Text.AlignVCenter }
            }
            Text { text: bridge.tr_tab; color: "#8e8ea6"; font.pixelSize: 11 }
        }
    }


    Component.onCompleted: { root.forceActiveFocus(); bridge.ready() }
}
