import time
import requests
import threading
import random
import bluetooth
from dataclasses import dataclass

# -----------------------------
# 1. CONFIGURATION
# -----------------------------
BLYNK_TOKEN = "8wh2dagKN4zQepkoMKEtN2e_pORYOTC3" 
BLYNK_SERVER = "ny3.blynk.cloud" 
# URL to SEND data (Batch)
BLYNK_UPDATE_URL = f"https://{BLYNK_SERVER}/external/api/batch/update"
# URL to TRIGGER events
BLYNK_EVENT_URL = f"https://{BLYNK_SERVER}/external/api/logEvent"
# URL to READ buttons (Get)
BLYNK_GET_URL = f"https://{BLYNK_SERVER}/external/api/get"

# TARGET MAC (Address of Pi 2)
TARGET_MAC = "88:A2:9E:30:38:EA" 

# Pins
PIN_TEMP = "V0"
PIN_HR   = "V1"
PIN_GSR  = "V2"
PIN_STATUS = "V3"
PIN_MUSIC_BTN = "V4" 
PIN_LED_BTN   = "V5"   

# -----------------------------
# 2. BLUETOOTH CLIENT
# -----------------------------
bt_sock = None

def connect_bluetooth():
    global bt_sock
    print(f"🔵 Connecting to Room Pi ({TARGET_MAC})...")
    try:
        bt_sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
        bt_sock.connect((TARGET_MAC, 1))
        print("✅ Bluetooth Connected!")
    except Exception as e:
        print(f"❌ Bluetooth Connection Failed: {e}")
        bt_sock = None

def send_bt_command(command):
    global bt_sock
    if bt_sock:
        try:
            bt_sock.send(command)
            print(f"📤 Sent BT: {command}")
        except:
            print("⚠️ Send failed. Reconnecting...")
            try: bt_sock.close()
            except: pass
            connect_bluetooth()

# -----------------------------
# 3. BUTTON CHECKER (The MQTT Replacement)
# -----------------------------
def check_blynk_buttons():
    """Polls the Blynk Cloud to see if buttons were pressed"""
    last_music_state = 0
    last_led_state = 0
    
    print("--- BUTTON POLLING STARTED ---")
    
    while True:
        try:
            # Check V4 (Music)
            r1 = requests.get(f"{BLYNK_GET_URL}?token={BLYNK_TOKEN}&pin={PIN_MUSIC_BTN}")
            current_music = int(r1.text)
            
            # Check V5 (LED)
            r2 = requests.get(f"{BLYNK_GET_URL}?token={BLYNK_TOKEN}&pin={PIN_LED_BTN}")
            current_led = int(r2.text)
            
            # LOGIC: Only send command if state CHANGED
            if current_music != last_music_state:
                cmd = "MUSIC_ON" if current_music == 1 else "MUSIC_OFF"
                print(f"📱 App Button Change: {cmd}")
                send_bt_command(cmd)
                last_music_state = current_music
                
            if current_led != last_led_state:
                cmd = "LED_ON" if current_led == 1 else "LED_OFF"
                print(f"📱 App Button Change: {cmd}")
                send_bt_command(cmd)
                last_led_state = current_led

        except Exception as e:
            # Fail silently to keep loop running
            pass
            
        time.sleep(1.0) # Check every 1 second

# -----------------------------
# 4. SENSOR SIMULATION
# -----------------------------
@dataclass
class RawState:
    temp_c: float = 36.5
    gsr_v: float = 1.0
    beat_counter: int = 0
    
class SharedState:
    def __init__(self):
        self.lock = threading.Lock()
        self.raw = RawState()
    def update(self, **kwargs):
        with self.lock:
            for k, v in kwargs.items():
                setattr(self.raw, k, v)
    def snapshot(self) -> RawState:
        with self.lock:
            return RawState(**self.raw.__dict__)

class SensorManager:
    def __init__(self, state):
        self.state = state
        self.running = True
    def start(self):
        threading.Thread(target=self.run_sim, daemon=True).start()

    def run_sim(self):
        t0 = time.time()
        last_beat = 0
        while self.running:
            t = time.time() - t0
            # Stress Simulation (30s-45s)
            is_stressed = (int(t) % 60) in range(30, 45)
            
            new_temp = 37.0 + random.uniform(-0.1, 0.1)
            new_gsr = 3.5 if is_stressed else 1.2
            target_bpm = 120 if is_stressed else 75
            beat_interval = 60.0 / target_bpm
            
            if time.time() - last_beat >= beat_interval:
                current_beats = self.state.snapshot().beat_counter
                self.state.update(beat_counter=current_beats + 1)
                last_beat = time.time()
                
            self.state.update(temp_c=new_temp, gsr_v=new_gsr)
            time.sleep(0.05)

# -----------------------------
# 5. MAIN LOOP
# -----------------------------
def main():
    print("--- MONITOR SYSTEM (HTTP ONLY) ---")
    
    connect_bluetooth()
    
    # Start the Button Poller in background
    threading.Thread(target=check_blynk_buttons, daemon=True).start()
    
    state = SharedState()
    SensorManager(state).start()
    
    window_start = time.time()
    last_beat_count = 0
    was_stressed = False

    while True:
        if time.time() - window_start >= 5:
            snap = state.snapshot()
            hr_bpm = int((snap.beat_counter - last_beat_count) * (60 / 5))
            last_beat_count = snap.beat_counter
            
            stress_detected = (hr_bpm > 100 or snap.gsr_v > 2.5)
            status_text = "Stressed" if stress_detected else "Relaxed"

            # UPLOAD DATA
            try:
                params = {
                    "token": BLYNK_TOKEN,
                    PIN_TEMP: f"{snap.temp_c:.2f}",
                    PIN_HR: str(hr_bpm),
                    PIN_GSR: f"{snap.gsr_v:.2f}",
                    PIN_STATUS: status_text,
                }
                requests.get(BLYNK_UPDATE_URL, params=params, timeout=2)
                print(f"⬆️ Data: HR={hr_bpm} | Status={status_text}")
            except:
                print("⚠️ Upload Failed")

            # ALERT LOGIC (Notification Only)
            if stress_detected and not was_stressed:
                print("🚨 STRESS ALERT SENT!")
                try:
                    requests.get(BLYNK_EVENT_URL, params={
                        "token": BLYNK_TOKEN,
                        "code": "stress_alert",
                        "description": f"HR: {hr_bpm}"
                    })
                except: pass
                was_stressed = True
                
            elif not stress_detected:
                was_stressed = False

            window_start = time.time()
        
        time.sleep(0.1)

if __name__ == "__main__":
    main()