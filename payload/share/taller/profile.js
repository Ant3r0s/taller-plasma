const book = "com.taller.cuaderno";
const desk = "com.taller.mesa";
const monitors = options.outputs;
const external = monitors.find(output => output.name.startsWith("HDMI-"))
    || monitors.find(output => !/^(eDP|LVDS)/.test(output.name)) || monitors[0];

function outputIndex(screen) {
    if (screen < 0 || screen >= screenCount) return -1;
    const rect = screenGeometry(screen);
    return monitors.findIndex(output => output.x === rect.x && output.y === rect.y
        && output.width === rect.width && output.height === rect.height);
}

for (const desktop of desktops()) {
    const index = outputIndex(desktop.screen);
    const target = index >= 0 && monitors[index] === external;
    if (phase === "retirar") {
        for (const widget of desktop.widgets())
            if (!target && [book, desk].includes(widget.type)) widget.remove();
    } else if (target && ["cuaderno","mesa"].includes(phase)) {
        const widgetType = phase === "cuaderno" ? book : desk;
        if (desktop.widgets().some(widget => widget.type === widgetType)) continue;
        const width = Math.min(496, monitors[index].width - 48);
        const x = monitors[index].width - width - 32;
        const y = phase === "cuaderno" ? 64 : 176;
        if (!desktop.addWidget(widgetType, x, y, width, phase === "cuaderno" ? 96 : 336))
            throw new Error("No se pudo añadir " + widgetType);
    } else if (phase === "fondo" && index >= 0) {
        desktop.wallpaperPlugin = "org.kde.image";
        desktop.currentConfigGroup = ["Wallpaper","org.kde.image","General"];
        desktop.writeConfig("Image", options.wallpaper[String(index)]);
        desktop.writeConfig("FillMode", 2);
        desktop.reloadConfig();
    }
}

if (phase === "dock") {
    const screen = Array.from({length:screenCount}, (_, index) => index)
        .find(index => monitors[outputIndex(index)] === external);
    if (screen === undefined) throw new Error("No se pudo identificar la salida del Taller.");
    let dock = panels().find(panel => {
        panel.currentConfigGroup = ["General"];
        return panel.readConfig("TallerDock", false) === true;
    });
    if (!dock) {
        dock = new Panel();
        dock.currentConfigGroup = ["General"];
        dock.writeConfig("TallerDock", true);
        dock.addWidget("com.taller.menu");
        dock.addWidget("org.kde.plasma.icontasks");
        dock.addWidget("com.taller.mesa");
        dock.addWidget("org.kde.plasma.digitalclock");
    }
    dock.screen = screen;
    dock.location = "bottom";
    dock.alignment = "center";
    dock.floating = true;
    dock.lengthMode = "fit";
    dock.opacity = "translucent";
    dock.hiding = "dodgewindows";
}
