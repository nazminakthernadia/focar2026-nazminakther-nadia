import time
import socket
import network
import dht
import machine
from machine import Pin, PWM
try:
    from umqtt.simple import MQTTClient
except ImportError:
    MQTTClient = None

# ---------- Wi-Fi / MQTT settings ----------
SSID = "@na.mah"
PASSWORD = "12345678"

BROKER = "iot.research.hamk.fi"
STUDENT_ID = "2506056"
TOPIC_TEMP = ("HAMK/Fo/DHT22/" + STUDENT_ID + "/temperature").encode()
TOPIC_HUM = ("HAMK/Fo/DHT22/" + STUDENT_ID + "/humidity").encode()

DHT_PIN = 21
LED_TIME = 0.5

sensor = dht.DHT22(machine.Pin(DHT_PIN))
led = machine.Pin("LED", machine.Pin.OUT)

# ---------- Motor settings (FoCar) ----------
e1 = PWM(Pin(28))
m1 = Pin(27, Pin.OUT)
e2 = PWM(Pin(26))
m2 = Pin(22, Pin.OUT)
e1.freq(1000)
e2.freq(1000)

R_FWD = 0
L_FWD = 0

SPEED = 40000
MOVE_TIME = 0.6
TURN_TIME = 0.35
SIDE_TIME = 1.5


def stop():
    e1.duty_u16(0)
    e2.duty_u16(0)


def drive(right_dir, left_dir, seconds):
    m1.value(right_dir)
    m2.value(left_dir)
    e1.duty_u16(SPEED)
    e2.duty_u16(SPEED)
    time.sleep(seconds)
    stop()


def forward(t=MOVE_TIME):
    drive(R_FWD, L_FWD, t)


def backward(t=MOVE_TIME):
    drive(1 - R_FWD, 1 - L_FWD, t)


def turn_left(t=TURN_TIME):
    drive(R_FWD, 1 - L_FWD, t)


def turn_right(t=TURN_TIME):
    drive(1 - R_FWD, L_FWD, t)


def run_route():
    for i in range(4):
        forward(SIDE_TIME)
        time.sleep(0.3)
        turn_right()
        time.sleep(0.3)


stop()


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(SSID, PASSWORD)
        print("Connecting to a network...")
        while not wlan.isconnected():
            time.sleep(1)
    ip = wlan.ifconfig()[0]
    print("IP address:", ip)
    return ip


def send_readings():
    try:
        sensor.measure()
        temp = sensor.temperature()
        hum = sensor.humidity()

        led.on()

        client_id = b"picow_http_" + str(time.ticks_ms()).encode()
        client = MQTTClient(client_id, BROKER, keepalive=60)
        client.connect()
        client.publish(TOPIC_TEMP, str(temp).encode())
        client.publish(TOPIC_HUM, str(hum).encode())
        client.disconnect()

        time.sleep(LED_TIME)
        led.off()

        print("Button pressed -> MQTT SENT: temperature {} C, humidity {} %".format(temp, hum))
        return "MQTT message sent. Temperature: {} C, Humidity: {} %".format(temp, hum)

    except Exception as e:
        led.off()
        print("Error:", e)
        return "Error: {}".format(e)


ACTIONS = {
    "/forward": forward,
    "/backward": backward,
    "/left": turn_left,
    "/right": turn_right,
    "/stop": stop,
    "/route": run_route,
}

STYLE = "font-size: 26px; width: 160px; height: 80px; margin: 6px;"


def button(path, label):
    return '<form action="{}" method="get" style="display:inline;"><button type="submit" style="{}">{}</button></form>'.format(path, STYLE, label)


def make_page(message):
    html = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FoCar control</title>
</head>
<body style="font-family: Arial; text-align: center; margin-top: 20px;">
<h1>FoCar control</h1>
<div>{fwd}</div>
<div>{left}{stop}{right}</div>
<div>{back}</div>
<div style="margin-top: 20px;">{route}</div>
<div style="margin-top: 20px;">{send}</div>
<p style="font-size: 20px;">{msg}</p>
</body>
</html>""".format(
        fwd=button("/forward", "Forward"),
        left=button("/left", "Left"),
        stop=button("/stop", "STOP"),
        right=button("/right", "Right"),
        back=button("/backward", "Backward"),
        route=button("/route", "Run route"),
        send=button("/send", "Send DHT22 to MQTT"),
        msg=message,
    )
    return html


ip = connect_wifi()

addr = socket.getaddrinfo("0.0.0.0", 80)[0][-1]
server = socket.socket()
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(addr)
server.listen(1)
print("Open this address in a browser: http://" + ip)

while True:
    conn, client_addr = server.accept()
    action = None
    message = ""
    try:
        request = conn.recv(1024).decode()
        first_line = request.split("\r\n")[0]
        print("Request:", first_line)

        parts = first_line.split(" ")
        path = parts[1] if len(parts) > 1 else "/"
        path = path.split("?")[0]

        if path == "/send":
            message = send_readings()
        elif path in ACTIONS:
            action = ACTIONS[path]
            message = "Command: " + path[1:]

        conn.send("HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\n")
        conn.send(make_page(message))
    except Exception as e:
        print("Request error:", e)
    finally:
        conn.close()

    if action:
        try:
            print("Running:", message)
            action()
        except Exception as e:
            stop()
            print("Motor error:", e)