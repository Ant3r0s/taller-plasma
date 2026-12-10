registerShortcut("TallerVoice", "Taller: escuchar", "Meta+Alt+V", () => {
    callDBus("org.freedesktop.systemd1", "/org/freedesktop/systemd1",
             "org.freedesktop.systemd1.Manager", "StartUnit", "taller-hablar.service", "replace");
});

registerShortcut("TallerWheel", "Taller: rueda de cobre", "Meta+Alt+W", () => {
    callDBus("org.freedesktop.systemd1", "/org/freedesktop/systemd1",
             "org.freedesktop.systemd1.Manager", "StartUnit", "taller-rueda.service", "replace");
});

workspace.windowAdded.connect(window => {
    const id = String(window.desktopFileName || window.resourceClass).toLowerCase();
    if (id !== "taller-rueda") return;
    const cursor = workspace.cursorPos;
    const screen = workspace.screenAt(cursor) || workspace.activeScreen;
    const desktop = workspace.currentDesktopForScreen(screen);
    const area = workspace.clientArea(KWin.MaximizeArea, screen, desktop);
    const width = Math.min(560, area.width);
    const height = Math.min(500, area.height);
    const x = Math.max(area.x, Math.min(cursor.x - width / 2, area.x + area.width - width));
    const y = Math.max(area.y, Math.min(cursor.y - height / 2, area.y + area.height - height));
    if (window.output !== screen) workspace.sendClientToScreen(window, screen);
    window.desktops = [desktop];
    window.skipTaskbar = true;
    window.keepAbove = true;
    area.x = x;
    area.y = y;
    area.width = width;
    area.height = height;
    window.frameGeometry = area;
    workspace.activeWindow = window;
});
