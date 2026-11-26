"""Exercise a fresh, disposable Android phone AVD with modem SMS and a loopback sink.

Usage: python3 tests/emulator_sms.py emulator-5580 app/build/outputs/apk/debug/app-debug.apk
Requires platform-tools on PATH. Run once per clean AVD; the app is left installed.
"""
import argparse
import json
import queue
import re
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, HTTPServer


PACKAGE = "com.wj.smsforwarder"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial")
    parser.add_argument("apk")
    parser.add_argument("--fixture", action="store_true", help="seed fresh emulator preferences instead of using UI setup")
    parser.add_argument("--feishu", action="store_true", help="also verify the Feishu payload locally")
    args = parser.parse_args()
    if not re.fullmatch(r"emulator-\d+", args.serial):
        parser.error("requires a disposable Android Emulator")

    def adb(*args_, timeout=45):
        return subprocess.check_output(
            ["adb", "-s", args.serial, *args_], text=True, timeout=timeout
        ).strip()

    if "package:" + PACKAGE in adb("shell", "pm", "list", "packages", PACKAGE).splitlines():
        parser.error("use a fresh AVD without an installed forwarder")
    events = queue.Queue()
    fail_once = threading.Event()

    class Sink(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if fail_once.is_set():
                fail_once.clear()
                self.send_response(503)
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"code":0}')
            events.put(data)

        def log_message(self, *args_):
            pass

    def tap(resource):
        labels = []
        active_package = ""
        for attempt in range(7):
            result = adb("shell", "uiautomator", "dump", "/data/local/tmp/sms-ui.xml")
            if "dumped to" not in result.lower():
                time.sleep(1)
                continue
            xml = adb("shell", "cat", "/data/local/tmp/sms-ui.xml")
            root = ET.fromstring(xml)
            active_package = root[0].get("package")
            labels = [node.get("text", "") for node in root.iter("node")]
            if any("internal problem with your device" in label.lower() for label in labels):
                # Some old AOSP images display a system warning on a cold boot.
                for node in root.iter("node"):
                    if node.get("resource-id") == "android:id/button1":
                        x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
                        adb("shell", "input", "tap", str((x1+x2)//2), str((y1+y2)//2))
                        break
                continue
            for node in root.iter("node"):
                if node.get("resource-id") == PACKAGE + ":id/" + resource:
                    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
                    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
                    return
            _, _, width, height = map(int, re.findall(r"\d+", root[0].get("bounds")))
            start, end = height * 3 // 4, height // 3
            if attempt < 3:
                start, end = end, start
            adb("shell", "input", "swipe", str(width // 2), str(start),
                str(width // 2), str(end), "280")
        raise RuntimeError(f"control not visible: {resource}; {active_package}; {labels[:15]}")

    def sms(body):
        result = adb("emu", "sms", "send", "15555210000", body)
        if "OK" not in result:
            raise RuntimeError(result)

    def received(body, code):
        try:
            data = events.get(timeout=45)
        except queue.Empty:
            print("AVD diagnostics: SIM =", adb("shell", "getprop", "gsm.sim.state"),
                  "reverse =", adb("reverse", "--list"), flush=True)
            prefs = adb("shell", "run-as", PACKAGE, "cat", "shared_prefs/forwarder.xml")
            last = ET.fromstring(prefs).find("string[@name='last_result']")
            print("Last synthetic delivery:", last.text if last is not None else "none", flush=True)
            raise TimeoutError("no POST for " + body) from None
        assert data.get("body") == body and data.get("code") == code, data
        assert data["from"].endswith("5555210000") and data["type"] == "sms", data

    def roundtrip(stage, code):
        body = "Lab verification code " + code
        sms(body)
        received(body, code)
        print("PASS", stage, flush=True)
        return body

    def quiet():
        try:
            extra = events.get(timeout=5)
        except queue.Empty:
            return
        raise AssertionError("unexpected POST: " + str(extra))

    with HTTPServer(("127.0.0.1", 0), Sink) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = "tcp:" + str(server.server_port)
        adb("reverse", port, port)
        try:
            assert "Success" in adb("install", "-g", args.apk)
            if args.fixture:
                settings = ET.Element("map")
                ET.SubElement(settings, "string", name="mode").text = "custom"
                ET.SubElement(settings, "string", name="url").text = f"http://127.0.0.1:{server.server_port}"
                ET.SubElement(settings, "boolean", name="enabled", value="true")
                adb("shell", "run-as", PACKAGE, "mkdir", "-p", "shared_prefs")
                subprocess.run(
                    ["adb", "-s", args.serial, "shell",
                     f"run-as {PACKAGE} sh -c 'cat > shared_prefs/forwarder.xml'"],
                    input=ET.tostring(settings), check=True, timeout=15,
                )
                print("SETUP fresh debug AVD with local preferences fixture", flush=True)
            adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
            adb("shell", "input", "keyevent", "KEYCODE_MENU")
            adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.MainActivity")
            if not args.fixture:
                tap("rbCustom")
                tap("etUrl")
                adb("shell", "input", "text", "http://127.0.0.1:" + str(server.server_port))
                adb("shell", "input", "keyevent", "KEYCODE_BACK")
                tap("swEnabled")
                # Leaving the activity triggers its normal onPause save. Verify the
                # persisted fixture before attributing a failure to modem delivery.
                for attempt in range(3):
                    adb("shell", "input", "keyevent", "KEYCODE_HOME")
                    adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.MainActivity")
                    prefs = ET.fromstring(adb("shell", "run-as", PACKAGE, "cat", "shared_prefs/forwarder.xml"))
                    mode = prefs.findtext("string[@name='mode']")
                    enabled = prefs.find("boolean[@name='enabled']").get("value") == "true"
                    assert prefs.findtext("string[@name='url']") == "http://127.0.0.1:" + str(server.server_port)
                    if enabled and mode == "custom":
                        break
                    if mode != "custom":
                        tap("rbCustom")
                    if not enabled:
                        tap("swEnabled")
                else:
                    raise RuntimeError("could not configure the test endpoint through the UI")
            first = roundtrip("visible activity", "431201")
            sms(first)
            sms("Lab ordinary message")
            quiet()
            print("PASS duplicate and ordinary SMS suppression (5s observation)", flush=True)
            adb("shell", "input", "keyevent", "KEYCODE_HOME")
            adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
            for _ in range(10):
                power = adb("shell", "dumpsys", "power")
                if re.search(r"mWakefulness=(Asleep|Dozing)|Display Power: state=OFF", power):
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("device did not enter screen-off state")
            roundtrip("screen off", "431202")
            adb("reboot")
            adb("wait-for-device", timeout=120)
            deadline = time.monotonic() + 180
            while adb("shell", "getprop", "sys.boot_completed") != "1":
                if time.monotonic() > deadline:
                    raise RuntimeError("boot timed out")
                time.sleep(2)
            adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
            adb("shell", "input", "keyevent", "KEYCODE_MENU")
            if int(adb("shell", "getprop", "ro.build.version.sdk")) >= 26:
                adb("shell", "wm", "dismiss-keyguard")
            adb("reverse", port, port)
            # sys.boot_completed can precede telephony and user storage readiness.
            deadline = time.monotonic() + 90
            while adb("shell", "getprop", "gsm.sim.state").split(",")[0] not in ("READY", "LOADED"):
                if time.monotonic() > deadline:
                    raise RuntimeError("simulated SIM not ready after reboot")
                time.sleep(1)
            roundtrip("after reboot and unlock without opening app", "431203")
            fail_once.set()
            roundtrip("HTTP 503 then successful retry", "431205")
            adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
            adb("shell", "dumpsys", "battery", "unplug")
            try:
                # AOSP phone images may ship with Doze disabled by default.
                adb("shell", "dumpsys", "deviceidle", "enable")
                idle = adb("shell", "dumpsys", "deviceidle", "force-idle")
                state = adb("shell", "dumpsys", "deviceidle")
                if re.search(r"\bmState=IDLE\b", state):
                    try:
                        roundtrip("forced deep idle", "431204")
                    except TimeoutError:
                        print("LIMIT no POST within 45s in deep idle", flush=True)
                        adb("shell", "dumpsys", "deviceidle", "whitelist", "+" + PACKAGE)
                        # Only the local test app's battery exemption is changed.
                        roundtrip("deep idle with battery exemption", "431206")
                else:
                    print("SKIP deep idle; system did not confirm IDLE:", idle, flush=True)
            finally:
                adb("shell", "dumpsys", "deviceidle", "whitelist", "-" + PACKAGE)
                adb("shell", "dumpsys", "deviceidle", "unforce")
                adb("shell", "dumpsys", "battery", "reset")
            if args.feishu:
                adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
                adb("shell", "input", "keyevent", "KEYCODE_MENU")
                adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.MainActivity")
                tap("rbFeishu")
                tap("btnSave")
                body = "Lab verification code 431207"
                sms(body)
                data = events.get(timeout=45)
                assert data["msg_type"] == "text" and body in data["content"]["text"], data
                print("PASS Feishu JSON at local sink", flush=True)
            if not args.fixture:
                adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
                adb("shell", "input", "keyevent", "KEYCODE_MENU")
                adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.MainActivity")
                tap("btnKeepAlive")
                for _ in range(16):
                    top = adb("shell", "dumpsys", "activity", "activities")
                    if any("com.android.settings/" in line and "ResumedActivity" in line
                           for line in top.splitlines()):
                        break
                    time.sleep(0.5)
                else:
                    raise RuntimeError("system settings did not open")
                print("PASS system settings fallback", flush=True)
        finally:
            adb("reverse", "--remove", port)
            server.shutdown()


if __name__ == "__main__":
    main()
