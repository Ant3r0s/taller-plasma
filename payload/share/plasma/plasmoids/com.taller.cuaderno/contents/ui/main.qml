pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as Support

PlasmoidItem {
    id: root
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    preferredRepresentation: fullRepresentation

    Support.DataSource {
        id: launcher
        engine: "executable"
        connectedSources: []
        onNewData: function(source, data) { disconnectSource(source); }
    }

    fullRepresentation: FocusScope {
        id: card
        implicitWidth: 298
        implicitHeight: 103
        Layout.minimumWidth: 250
        Layout.minimumHeight: 89
        readonly property bool lit: pointer.hovered || activeFocus

        HoverHandler { id: pointer }
        Rectangle {
            anchors.fill: parent
            color: card.lit ? "#f429261e" : "#b329261e"
            border.color: card.lit ? "#c29c72" : "#a47d54"
            radius: 14
            Behavior on color { ColorAnimation { duration: 160 } }
            Behavior on border.color { ColorAnimation { duration: 160 } }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 10
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                Image {
                    Layout.preferredWidth: 24
                    Layout.preferredHeight: 24
                    source: Qt.resolvedUrl("../assets/cuaderno.svg")
                }
                Text {
                    Layout.fillWidth: true
                    color: "#f1d7af"
                    text: "Cuaderno del Taller"
                    font.family: "DejaVu Serif"
                    font.pixelSize: 16
                    font.bold: true
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 5
                Repeater {
                    model: [
                        { label: "Manual", args: "" },
                        { label: "Herramientas", args: " --herramientas" },
                        { label: "Ventanas", args: " --ventanas" }
                    ]
                    delegate: Controls.Button {
                        id: shortcut
                        required property var modelData
                        Layout.fillWidth: true
                        text: modelData.label
                        Accessible.name: modelData.label
                        onClicked: launcher.connectSource("/usr/bin/python @TALLER_HOME@/.local/share/taller/cuaderno.py" + modelData.args)
                        contentItem: Text {
                            text: shortcut.text
                            color: "#f3e5cd"
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                        background: Rectangle {
                            implicitHeight: 31
                            radius: 5
                            color: shortcut.hovered || shortcut.activeFocus ? "#554331" : "#373025"
                            border.color: shortcut.hovered || shortcut.activeFocus ? "#bea074" : "#64523b"
                        }
                    }
                }
            }
        }
    }
}
