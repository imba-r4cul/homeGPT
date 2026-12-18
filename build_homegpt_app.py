"""Rebuild the MIT App Inventor project using Python 3.10, requires Flask."""
import json
import itertools
import xml.etree.ElementTree as ET
from pathlib import Path
from textwrap import dedent
from zipfile import ZipFile, ZIP_DEFLATED

from mobile_server import lan_address, pairing_code


def build_project(out, host, key):
    """Write a private archive for one paired PC."""
    versions = dict(Form=31, Label=5, Button=7, HorizontalArrangement=4,
                    Web=8, Clock=4, Notifier=6)
    types = {}
    ids = itertools.count(100)
    navy, teal, muted, white = "&HFF132E41", "&HFF006D64", "&HFF486377", "&HFFFFFFFF"
    paper = "&HFFF2F6F8"


    def component(parent, name, kind, **props):
        assert name not in types
        types[name] = kind
        c = {"$Name": name, "$Type": kind, "$Version": str(versions[kind]),
             "Uuid": str(next(ids)) if parent is not None else "0",
             **{k: str(v) for k, v in props.items()}}
        if parent is not None:
            parent.setdefault("$Components", []).append(c)
        return c


    screen = component(None, "Screen1", "Form", AppName="HomeGPT", Title="HomeGPT",
                       TitleVisible="False", Scrollable="True", AlignHorizontal=3,
                       BackgroundColor=paper, Sizing="Responsive", Theme="AppTheme.Light.NoActionBar",
                       PrimaryColor=navy, PrimaryColorDark=navy, AccentColor=teal)


    def row(name, bg=white, height=54):
        return component(screen, name, "HorizontalArrangement", Width=-1094,
                         Height=height, BackgroundColor=bg, AlignVertical=2, AlignHorizontal=3)


    def label(parent, name, text, width=-1092, size=14, color=navy, bold=False, align=0):
        component(parent, name, "Label", Text=text, Width=width, FontSize=size,
                  TextColor=color, FontBold=bold, TextAlignment=align, HasMargins="False")


    def button(parent, name, text, width, bg=teal):
        component(parent, name, "Button", Width=width, Height=44, Text=text,
                  FontSize=13, FontBold="True", TextColor=white, BackgroundColor=bg, Shape=1)


    def section(name, text):
        label(row(name+"Band", paper, 36), name, text, size=12, color=muted, bold=True)


    head = row("HeaderBar", navy, 64)
    label(head, "Brand", "HomeGPT", -1044, 23, white, True)
    label(head, "LinkState", "Disconnected", -1044, 14, "&HFF92E7D6", True, 2)
    section("PairTitle", "01    CONNECT TO BADI")
    button(screen, "ConnectButton", "Connect", -1094)
    label(screen, "Notice", "Use the same Wi-Fi as Badi.", size=13, color=muted)
    label(screen, "KitchenStatus", "Kitchen IR offline", size=16, color=muted, bold=True, align=1)
    label(screen, "KitchenLog", "", size=12, color=muted)
    section("ClimateTitle", "02    ROOM CONDITIONS")
    metrics = row("Climate", navy, 65)
    label(metrics, "Temperature", "Temp  —", -1045, 17, white, True, 1)
    label(metrics, "Humidity", "Humidity  —", -1045, 16, white, True, 1)
    section("LightsTitle", "03    LIGHTS & FAN")
    devices = dict(Living="Living room", Kitchen="Kitchen", Bedroom="Bedroom",
                   Master="Master bed", Fan="Master fan")
    paths = {}
    for name, title in devices.items():
        line = row(name+"Row")
        label(line, name+"Name", title, -1032, 14, navy, True)
        label(line, name+"State", "—", -1021, 12, muted, False, 1)
        for action, bg in [("On", teal), ("Off", muted)]:
            button(line, name+action, action, -1018, bg)
            paths[name+action] = "/"+name.lower()+"/"+action.lower()
    section("GroupTitle", "04    WHOLE HOUSE")
    group = row("GroupActions", paper)
    button(group, "LightsOn", "All lights on", -1046)
    button(group, "LightsOff", "All lights off", -1046, muted)
    button(screen, "EverythingOff", "Turn everything off", -1094, "&HFF923D37")
    paths.update(LightsOn="/lights/on", LightsOff="/lights/off", EverythingOff="/everything/off")
    label(screen, "Footnote", "Unknown means no recent confirmation.\n", size=12, color=muted)
    component(screen, "Api", "Web", Timeout=8500, SaveResponse="False")
    component(screen, "KitchenAlerts", "Notifier")
    component(screen, "Refresh", "Clock", TimerInterval=1500, TimerEnabled="False",
              TimerAlwaysFires="False")

    xml = ET.Element("xml", xmlns="http://www.w3.org/1999/xhtml")


    def block(kind, fields=None, values=None, mutation=None, statements=None):
        b = ET.Element("block", type=kind, id="b"+str(next(ids)))
        if mutation is not None:
            ET.SubElement(b, "mutation", mutation)
        for k, v in (fields or {}).items():
            ET.SubElement(b, "field", name=k).text = str(v)
        for k, v in (values or {}).items():
            ET.SubElement(b, "value", name=k).append(v)
        for k, body in (statements or {}).items():
            parent = ET.SubElement(b, "statement", name=k)
            for i, child in enumerate(body):
                if i:
                    parent = ET.SubElement(prev, "next")
                parent.append(child)
                prev = child
        return b


    def top(b, x, y):
        b.attrib.update(x=str(x), y=str(y))
        xml.append(b)


    def meta(name, **kwargs):
        return dict(component_type=types[name], instance_name=name, is_generic="false", **kwargs)


    def event(name, ev, body, x, y):
        top(block("component_event", {"COMPONENT_SELECTOR": name},
                  mutation=meta(name, event_name=ev), statements={"DO": body}), x, y)


    def prop(name, key="Text", value=None):
        op = "get" if value is None else "set"
        return block("component_set_get", {"COMPONENT_SELECTOR": name, "PROP": key},
                     {} if value is None else {"VALUE": value}, meta(name, property_name=key, set_or_get=op))


    def call(name, method, *args):
        return block("component_method", {"COMPONENT_SELECTOR": name},
                     {"ARG"+str(i): a for i, a in enumerate(args)}, meta(name, method_name=method))


    def txt(s):
        return block("text", {"TEXT": s})


    def boolean(b):
        return block("logic_boolean", {"BOOL": str(b).upper()})


    def var(name):
        return block("lexical_variable_get", {"VAR": "global "+name})


    def param(name):
        b = block("lexical_variable_get", {"VAR": name}, mutation={})
        ET.SubElement(b.find("mutation"), "eventparam", name=name)
        return b


    def assign(name, value):
        return block("lexical_variable_set", {"VAR": "global "+name}, {"VALUE": value})


    def multi(kind, *args):
        return block(kind, values={"ADD"+str(i): a for i, a in enumerate(args)},
                     mutation={"items": str(len(args))})


    def join(*args):
        return multi("text_join", *args)


    def items(*args):
        return multi("lists_create_with", *args)


    def condition(test, yes, no=None):
        return block("controls_if", values={"IF0": test}, mutation={"else":"1"} if no else None,
                     statements={"DO0": yes, **({"ELSE": no} if no else {})})


    def equals(a, b):
        return block("logic_compare", {"OP":"EQ"}, {"A":a, "B":b})


    def display(name, value):
        return prop(name, "Text", txt(value) if isinstance(value, str) else value)


    def timer(enabled):
        return prop("Refresh", "TimerEnabled", boolean(enabled))


    def lookup(key, default="—"):
        return block("lists_lookup_in_pairs", values={"KEY":txt(key), "LIST":var("payload"),
                                                      "NOTFOUND":txt(default)})

    for i, (name, initial) in enumerate([("busy", boolean(False)), ("base", txt("")), ("payload", items()),
                                        ("cursor", txt(""))]):
        top(block("global_declaration", {"NAME":name}, {"VALUE":initial}), 20, 20+i*95)



    def request(path):
        return [assign("busy", boolean(True)),
                prop("Api", "Url", join(var("base"), txt(path), txt("?since="), var("cursor"))),
                call("Api", "Get") if path == "/status" else call("Api", "PostText", txt(""))]


    def when_free(body):
        return condition(var("busy"), [display("Notice", "Busy. Tap again in a moment.")], body)


    event("ConnectButton", "Click", [when_free([
        timer(False), display("LinkState", "Connecting…"), display("Notice", "Checking the PC…"),
        assign("base", txt(f"http://{host}:5000")),
        prop("Api", "RequestHeaders", items(items(txt("X-HomeGPT-Key"), txt(key)))),
        *request("/status")])], 20, 600)

    event("Refresh", "Timer", [condition(equals(var("busy"), boolean(False)), request("/status"))], 20, 1600)

    for i, (name, path) in enumerate(paths.items()):
        event(name, "Click", [condition(prop("Refresh", "TimerEnabled"),
              [when_free([display("Notice", "Sending command…"), *request(path)])],
              [display("Notice", "Connect to the PC first.")])], 4200+(i%3)*1450, 20+(i//3)*850)


    def offline(message):
        return [timer(False), assign("busy", boolean(False)), display("LinkState", "Disconnected"),
                display("KitchenStatus", "Kitchen IR offline"), display("KitchenLog", ""),
                display("Notice", message), display("Temperature", "Temp  —"), display("Humidity", "Humidity  —"),
                *[display(n+"State", "—") for n in devices]]


    def code(number):
        return equals(param("responseCode"), block("math_number", {"NUM":number}))


    def kitchen_color(color):
        signed = int(color[2:], 16) - (1 << 32)
        return prop("KitchenStatus", "TextColor", block("math_number", {"NUM":signed}))


    def update():
        return [assign("payload", call("Api", "JsonTextDecode", param("responseContent"))),
                display("LinkState", lookup("status", "Check PC")),
                display("KitchenStatus", lookup("ir_state", "Restart HomeGPT for IR alerts")),
                display("KitchenLog", lookup("ir_history", "")),
                condition(equals(lookup("status"), txt("Kitchen alert")),
                          [kitchen_color("&HFFB42318")], [kitchen_color(teal)]),
                assign("cursor", lookup("ir_cursor", "")),
                condition(block("logic_compare", {"OP":"NEQ"},
                                {"A":lookup("ir_notice", ""), "B":txt("")}),
                          [call("KitchenAlerts", "ShowAlert", lookup("ir_notice", ""))]),
                display("Temperature", join(txt("Temp  "), lookup("temperature"))),
                display("Humidity", join(txt("Humidity  "), lookup("humidity"))),
                *[display(n+"State", lookup(n.lower())) for n in devices],
                display("Notice", lookup("message", "Live updates every 1.5 seconds."))]


    event("Api", "GotText", [
        assign("busy", boolean(False)),
        condition(code(200), [
            *update(), timer(True)],
            [condition(code(409), update(), offline("Check Badi's connection settings on the PC."))])
    ], 1300, 20)
    event("Api", "TimedOut", offline("Timed out. Check the PC and reconnect."), 20, 2130)
    event("Screen1", "ErrorOccurred", offline("Connection failed. Check Wi-Fi and reconnect."), 20, 2990)
    ET.SubElement(xml, "yacodeblocks", **{"ya-version":"232", "language-version":"36"})

    package = "appinventor.ai_homegpt.HomeGPTAlerts"
    project = dedent(f"""\
    main={package}.Screen1
    name=HomeGPTAlerts
    assets=../assets
    source=../src
    build=../build
    versioncode=1
    versionname=1.0
    useslocation=False
    aname=HomeGPT
    sizing=Responsive
    showlistsasjson=True
    actionbar=False
    theme=AppTheme.Light.NoActionBar
    color.primary=&HFF132E41
    color.primary.dark=&HFF132E41
    color.accent=&HFF006D64
    defaultfilescope=App
    """)
    source = "src/"+package.replace(".", "/")+"/Screen1"
    scm = {"authURL":["ai2.appinventor.mit.edu"], "YaVersion":"232", "Source":"Form", "Properties":screen}
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        z.writestr("youngandroidproject/project.properties", project)
        z.writestr(source+".scm", "#|\n$JSON\n"+json.dumps(scm, separators=(",",":"))+"\n|#")
        z.writestr(source+".bky", ET.tostring(xml, encoding="utf-8"))


if __name__ == "__main__":
    output = Path(__file__).with_name("HomeGPTAlerts.aia")
    build_project(output, lan_address(), pairing_code())
    print("Created private HomeGPTAlerts.aia. Keep the archive and APK out of Git.")
