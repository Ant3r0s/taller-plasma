import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as Support

PlasmoidItem {
    id: root
    readonly property var favorites: [{"id": "taller-agentes.desktop", "name": "Taller de agentes", "icon": "taller-agentes.svg", "local": true}, {"id": "taller-archivo.desktop", "name": "Archivo del Taller", "icon": "taller-archivo.svg", "local": true}, {"id": "taller-cuaderno.desktop", "name": "Cuaderno del Taller", "icon": "taller-cuaderno.svg", "local": true}, {"id": "taller-curro.desktop", "name": "Escena Curro", "icon": "taller-curro.svg", "local": true}, {"id": "taller-diagnostico.desktop", "name": "Diagnóstico del Taller", "icon": "taller-diagnostico.svg", "local": true}, {"id": "taller-hablar.desktop", "name": "Escuchar · Taller", "icon": "taller-voz.svg", "local": true}, {"id": "taller-localizar.desktop", "name": "Localizar ventanas", "icon": "taller-cuaderno.svg", "local": true}, {"id": "taller-mesas.desktop", "name": "Mesas guardadas", "icon": "taller-mesas.svg", "local": true}, {"id": "taller-rueda.desktop", "name": "Rueda de cobre", "icon": "taller-rueda.svg", "local": true}, {"id": "taller-sofa.desktop", "name": "Escena Sofá", "icon": "taller-sofa.svg", "local": true}, {"id": "taller-versiones.desktop", "name": "Versiones del Taller", "icon": "taller-versiones.svg", "local": true}, {"id": "taller-voz.desktop", "name": "Voz del Taller", "icon": "taller-voz.svg", "local": true}]
    readonly property string catalogCommand: "/usr/bin/python @TALLER_HOME@/.local/share/taller/catalog.py"
    property var installed: []
    property string query: ""
    property bool allApps: false
    readonly property var visibleApps: {
        const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
        if (!allApps && !terms.length) return favorites;
        const pool = installed.length ? installed : favorites;
        return pool.filter(app => terms.every(term =>
            (app.name + " " + (app.description || "") + " " + app.id).toLowerCase().includes(term)));
    }

    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    preferredRepresentation: compactRepresentation
    activationTogglesExpanded: true
    toolTipMainText: "Taller"
    toolTipSubText: "Menú de aplicaciones"
    Layout.preferredWidth: 42

    onExpandedChanged: function (isExpanded) {
        if (isExpanded) {
            exec.connectSource(catalogCommand);
            Qt.callLater(() => {
                if (fullRepresentationItem) fullRepresentationItem.focusSearch();
            });
        } else {
            query = "";
            allApps = false;
        }
    }

    Support.DataSource {
        id: exec
        engine: "executable"
        connectedSources: []
        onNewData: function(source, data) {
            disconnectSource(source);
            if (source !== root.catalogCommand) return;
            try { root.installed = JSON.parse(data.stdout); }
            catch (error) { console.warn("Taller: " + error); }
        }
    }

    function run(command) {
        exec.connectSource(command);
        expanded = false;
    }

    function launch(app) {
        if (app && /^[a-zA-Z0-9._+\-]+\.desktop$/.test(app.id))
            run("/usr/bin/gtk-launch " + app.id);
    }

    compactRepresentation: Controls.AbstractButton {
        id: trigger
        implicitWidth: 41
        implicitHeight: 36
        Layout.maximumWidth: 41
        Accessible.name: "Abrir el menú Taller"
        hoverEnabled: true
        onClicked: root.expanded = !root.expanded
        background: Rectangle {
            radius: 6
            color: trigger.hovered || root.expanded ? "#524331" : "transparent"
        }
        contentItem: Item {
            Image {
                anchors.centerIn: parent
                width: Math.min(parent.width, parent.height) - 5
                height: width
                source: Qt.resolvedUrl("../assets/taller-menu.svg")
                sourceSize: Qt.size(80, 80)
            }
        }
    }

    fullRepresentation: Rectangle {
        id: surface
        implicitWidth: 560
        implicitHeight: 493
        Layout.minimumWidth: 470
        Layout.minimumHeight: 390
        color: "#292921"
        border.color: "#9b7955"
        radius: 12

        function focusSearch() { search.forceActiveFocus(); }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 11
                Image {
                    source: Qt.resolvedUrl("../assets/taller-menu.svg")
                    Layout.preferredWidth: 41
                    Layout.preferredHeight: 41
                }
                Text {
                    text: "Taller"
                    color: "#f1d7af"
                    font.family: "DejaVu Serif"
                    font.pixelSize: 26
                    font.bold: true
                    Layout.fillWidth: true
                }
                Controls.Button {
                    text: "Manual"
                    onClicked: root.launch({id: "taller-cuaderno.desktop"})
                }
                Controls.Button {
                    text: "Energía"
                    onClicked: root.run("/usr/bin/qdbus6 org.kde.LogoutPrompt /LogoutPrompt promptAll")
                }
            }

            Controls.TextField {
                id: search
                Layout.fillWidth: true
                text: root.query
                placeholderText: "Buscar aplicaciones o herramientas"
                selectByMouse: true
                color: "#f4e3c9"
                placeholderTextColor: "#b1a28d"
                onTextEdited: {
                    root.query = text;
                    grid.positionViewAtBeginning();
                    grid.currentIndex = 0;
                }
                onAccepted: root.launch(root.visibleApps[grid.currentIndex])
                Keys.onEscapePressed: root.expanded = false
                Keys.onDownPressed: grid.forceActiveFocus()
                background: Rectangle {
                    implicitHeight: 38
                    radius: 6
                    color: "#353229"
                    border.color: search.activeFocus ? "#b59870" : "#6e604b"
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Controls.Button {
                    text: "Herramientas"
                    checkable: true
                    checked: !root.allApps
                    onClicked: { root.allApps = false; root.query = ""; grid.positionViewAtBeginning(); }
                }
                Controls.Button {
                    text: "Todas las aplicaciones"
                    checkable: true
                    checked: root.allApps
                    onClicked: { root.allApps = true; root.query = ""; grid.positionViewAtBeginning(); }
                }
                Item { Layout.fillWidth: true }
                Controls.Button {
                    text: "Bloquear"
                    onClicked: root.run("/usr/bin/loginctl lock-session")
                }
            }

            GridView {
                id: grid
                Layout.fillWidth: true
                Layout.fillHeight: true
                cellWidth: Math.floor(width / 3)
                cellHeight: 77
                clip: true
                model: root.visibleApps
                Controls.ScrollBar.vertical: Controls.ScrollBar {}
                Keys.onReturnPressed: root.launch(root.visibleApps[currentIndex])
                Keys.onEnterPressed: root.launch(root.visibleApps[currentIndex])
                Keys.onEscapePressed: root.expanded = false

                delegate: Controls.AbstractButton {
                    id: row
                    required property var modelData
                    width: grid.cellWidth - 5
                    height: grid.cellHeight - 5
                    hoverEnabled: true
                    Accessible.name: modelData.name
                    Controls.ToolTip.text: modelData.name
                    Controls.ToolTip.visible: hovered
                    Controls.ToolTip.delay: 500
                    onClicked: root.launch(modelData)
                    background: Rectangle {
                        radius: 7
                        color: row.hovered || row.activeFocus ? "#524636" : "#343229"
                        border.color: row.hovered || row.activeFocus ? "#ae8d65" : "#514738"
                    }
                    contentItem: ColumnLayout {
                        spacing: 2
                        Kirigami.Icon {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.preferredWidth: 35
                            Layout.preferredHeight: 35
                            source: row.modelData.local ? Qt.resolvedUrl("../assets/" + row.modelData.icon) : row.modelData.icon
                            fallback: "application-x-executable"
                        }
                        Text {
                            Layout.fillWidth: true
                            color: "#f3e5cd"
                            font.pixelSize: 12
                            horizontalAlignment: Text.AlignHCenter
                            elide: Text.ElideRight
                            text: row.modelData.name
                        }
                    }
                }
            }
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: "No hay aplicaciones que coincidan"
                visible: !root.visibleApps.length
                color: "#cdbba0"
            }
        }
    }
}
