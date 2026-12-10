pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import QtQuick.Controls as Controls
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support

PlasmoidItem {
    id: root
    property var counts: ({})
    property bool online: false
    property string reply: ""
    readonly property var mascot: root.counts._mascota || ({})
    readonly property bool engaged: root.agents.some(agent => (root.counts[agent.key] || 0) > 0)
    property string readCommand: 'cat "$XDG_RUNTIME_DIR/taller-agentes-status.json"'
    property string submitPrefix: "@TALLER_HOME@/.local/bin/taller-agentes --widget "
    readonly property var agents: root.counts._agents || []
    toolTipMainText: "Mesa de encargos"
    toolTipSubText: engaged ? "En marcha · " + (mascot.agent || "Agentes") : "Agentes en espera"
    preferredRepresentation: Plasmoid.formFactor === PlasmaCore.Types.Planar ? fullRepresentation : compactRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground

    P5Support.DataSource {
        id: exec
        engine: "executable"
        connectedSources: []
        onNewData: function(source, data) {
            disconnectSource(source)
            if (source.indexOf(root.submitPrefix) === 0) {
                root.reply = String(data.stdout || data.stderr || "").trim();
                return;
            }
            if (source !== root.readCommand) return
            try {
                root.counts = JSON.parse(data.stdout)
                root.online = true
            } catch (error) {
                root.online = false
                root.counts = {}
            }
        }
    }

    Timer {
        running: true
        repeat: true
        triggeredOnStart: true
        interval: 2600
        onTriggered: exec.connectSource(root.readCommand)
    }

    compactRepresentation: MouseArea {
        implicitWidth: 34
        implicitHeight: 34
        Layout.preferredWidth: 34
        Layout.maximumWidth: 34
        cursorShape: Qt.PointingHandCursor
        onClicked: root.expanded = !root.expanded
        Kirigami.Icon {
            anchors.centerIn: parent
            width: Math.min(28, parent.height - 2)
            height: width
            source: Qt.resolvedUrl("../assets/taller-agentes.svg")
        }
        Rectangle {
            visible: root.engaged || root.mascot.state === "error"
            width: 7
            height: width
            radius: width / 2
            anchors.right: parent.right
            anchors.top: parent.top
            color: root.mascot.state === "error" ? "#f29d82" : "#dfb887"
        }
    }

    fullRepresentation: FocusScope {
        id: card
        implicitWidth: 510
        implicitHeight: 350
        Layout.minimumWidth: 330
        Layout.minimumHeight: 285
        readonly property bool lit: pointer.hovered || activeFocus || root.engaged

        HoverHandler { id: pointer }
        Rectangle {
            anchors.fill: parent
            radius: 16
            color: card.lit ? "#f4292821" : "#b3292821"
            border.color: card.lit ? "#c29c72" : "#a47d54"
            Behavior on color { ColorAnimation { duration: 160 } }
            Behavior on border.color { ColorAnimation { duration: 160 } }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                Item {
                    Layout.preferredWidth: 42
                    Layout.preferredHeight: 40
                    Image {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 36
                        height: 36
                        y: 1
                        source: Qt.resolvedUrl("../assets/taller-agentes.svg")
                        SequentialAnimation on y {
                            running: root.engaged && root.mascot.state !== "waiting"
                            loops: Animation.Infinite
                            NumberAnimation { to: -2; duration: 540; easing.type: Easing.InOutSine }
                            NumberAnimation { to: 3; duration: 540; easing.type: Easing.InOutSine }
                        }
                    }
                    Rectangle {
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        width: 9
                        height: 9
                        radius: 5
                        color: root.mascot.state === "error" ? "#e39479" : root.engaged ? "#e3b585" : "#a8b589"
                    }
                }
                Text {
                    text: "Mesa de encargos"
                    font.pixelSize: 22
                    font.family: "serif"
                    font.bold: true
                    color: "#f0d7ae"
                    Layout.fillWidth: true
                }
                Controls.Button {
                    text: "Voz"
                    onClicked: exec.connectSource("/usr/bin/gtk-launch taller-hablar.desktop")
                }
                Controls.Button {
                    text: "Registro"
                    onClicked: exec.connectSource("@TALLER_HOME@/.local/bin/taller-agentes")
                }
            }
            Text {
                Layout.fillWidth: true
                text: !root.online ? "Taller sin conexión" : root.engaged ? "En marcha · " + (root.mascot.agent || "Agentes") : "En espera"
                color: "#cdb997"
                font.pixelSize: 11
            }
            GridLayout {
                id: tiles
                Layout.fillWidth: true
                columns: width >= 416 ? 4 : width >= 300 ? 3 : 2
                rowSpacing: 4
                columnSpacing: 4
                Repeater {
                    model: root.agents
                    delegate: Rectangle {
                        id: tile
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredHeight: 46
                        radius: 7
                        color: "#36342b"
                        border.color: tile.modelData.hue
                        Column {
                            anchors.fill: parent
                            anchors.margins: 5
                            Text {
                                width: parent.width
                                text: tile.modelData.name
                                color: tile.modelData.hue
                                font.bold: true
                                font.pixelSize: 11
                                elide: Text.ElideRight
                            }
                            Text {
                                width: parent.width
                                text: root.online ? ((root.counts._labels || {})[tile.modelData.key] || "EN ESPERA") : "SIN CONEXIÓN"
                                color: "#f2e7cf"
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                textFormat: Text.PlainText
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                order.text = tile.modelData.example
                                order.forceActiveFocus()
                                order.cursorPosition = order.length
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Controls.TextField {
                    id: order
                    Layout.fillWidth: true
                    placeholderText: "Escribe o elige un agente…"
                    maximumLength: 1000
                    onAccepted: send.clicked()
                }
                Controls.Button {
                    id: send
                    text: "Enviar"
                    enabled: order.text.trim().length > 0
                    onClicked: {
                        if (!order.text.trim()) return
                        const message = encodeURIComponent(order.text.trim()).replace(/'/g, "%27")
                        root.reply = "Enviando…"
                        exec.connectSource(root.submitPrefix + "'" + message + "'")
                        order.clear()
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: root.reply
                visible: text.length > 0
                color: "#efbe9b"
                font.pixelSize: 11
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                textFormat: Text.PlainText
            }
            Text {
                Layout.fillWidth: true
                Layout.fillHeight: true
                text: (root.counts._last || "En espera de actividad")
                color: "#d2c4a8"
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                font.pixelSize: 11
                textFormat: Text.PlainText
            }
        }
    }
}
