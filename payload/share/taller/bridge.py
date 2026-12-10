"""One-shot KWin scripting with a reply over the caller's session bus connection."""
import json

from gi.repository import Gio, GLib
from workspace import kwin

PATH = "/org/taller/Mesa"
INTERFACE = "org.taller.Mesa"
SCHEMA = Gio.DBusNodeInfo.new_for_xml(f"""<node>
  <interface name="{INTERFACE}">
    <method name="Resultado"><arg name="json" type="s" direction="in"/></method>
  </interface>
</node>""").interfaces[0]


def run(body):
    connection = Gio.bus_get_sync(Gio.BusType.SESSION)
    loop = GLib.MainLoop()
    data = []

    def reply(_conn, sender, _path, _interface, _method, parameters, invocation):
        if sender != owner:
            invocation.return_dbus_error(INTERFACE + ".Sender", "KWin debe enviar el resultado.")
            return
        try:
            data.append(json.loads(parameters.unpack()[0]))
        except ValueError:
            data.append({"error": "KWin devolvió un resultado ilegible."})
        invocation.return_value(GLib.Variant("()", ()))
        loop.quit()

    owner = connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
        "GetNameOwner", GLib.Variant("(s)", ("org.kde.KWin",)), GLib.VariantType.new("(s)"),
        Gio.DBusCallFlags.NONE, 1500).unpack()[0]
    registration = connection.register_object(PATH, SCHEMA, reply)
    code = f"""
const report = result => callDBus({json.dumps(connection.get_unique_name())},
                                  "{PATH}", "{INTERFACE}", "Resultado", JSON.stringify(result));
try {{
    const result = (() => {{
        {body}
    }})();
    report(result);
}} catch (problem) {{
    report({{error: String(problem)}});
}}
"""
    try:
        kwin(code)
        timer = GLib.timeout_add(2500, lambda: (loop.quit(), False)[1])
        try:
            loop.run()
        finally:
            if data:
                GLib.source_remove(timer)
    finally:
        connection.unregister_object(registration)
    if not data:
        raise RuntimeError("KWin no devolvió el resultado.")
    result = data[0]
    if "error" in result:
        raise RuntimeError(result["error"])
    return result
