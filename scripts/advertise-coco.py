"""Advertise Coco's Wi-Fi HTTPS listener through the Pi's Avahi daemon."""
import socket

import dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

DBusGMainLoop(set_as_default=True)
bus = dbus.SystemBus()
server = dbus.Interface(bus.get_object("org.freedesktop.Avahi", "/"), "org.freedesktop.Avahi.Server")
group = dbus.Interface(bus.get_object("org.freedesktop.Avahi", server.EntryGroupNew()),
                       "org.freedesktop.Avahi.EntryGroup")
group.AddService(socket.if_nametoindex("wlan0"), 0, dbus.UInt32(0), "Coco", "_coco._tcp",
                 "", "", dbus.UInt16(8443), dbus.Array([], signature="ay"))
group.Commit()
# Re-register after an Avahi daemon restart.
loop = GLib.MainLoop()
bus.add_signal_receiver(lambda *_: loop.quit(), signal_name="NameOwnerChanged",
                        dbus_interface="org.freedesktop.DBus", arg0="org.freedesktop.Avahi")
loop.run()
