import time
import math
import random
import threading
import requests
from dataclasses import dataclass

# -----------------------------
# 1. CONFIGURATION
# -----------------------------
BLYNK_TOKEN = "8wh2dagKN4zQepkoMKEtN2e_pORYOTC3" 

# Server Configuration (NY3 based on your setup)
BLYNK_SERVER = "ny3.blynk.cloud" 
BLYNK_BATCH_URL = f"https://{BLYNK_SERVER}/external/api/batch/update"
BLYNK_EVENT_URL = f"https://{BLYNK_SERVER}/external/api/logEvent" # <--- NEW URL

# Datastream pins
PIN_TEMP = "V0"   
PIN_HR   = "V1"   
PIN_GSR  = "V2"   
PIN_ST   = "V3"   

# Settings
AGG_WINDOW_SEC = 5 

# -----------------------------
# 2. STATE MANAGEMENT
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

# -----------------------------
# 3. BLYNK COMMUNICATION (UPDATED)
# -----------------------------
def blynk_send_data(temp, hr, gsr, status):
    """Updates the dashboard widgets"""
    params = {
        "token": BLYNK_TOKEN,
        PIN_TEMP: f"{temp:.2f}",
        PIN_HR: str(int(hr)),
        PIN_GSR: f"{gsr:.2f}",
        PIN_ST: status,
    }
    try:
        requests.get(BLYNK_BATCH_URL, params=params, timeout=5)
        return True
    except:
        return False

def trigger_notification(hr_value, gsr_value):
    """Triggers the Mobile Push Notification"""
    print(" >>> 🚨 TRIGGERING MOBILE ALERT! 🚨 <<<")
    params = {
        "token": BLYNK_TOKEN,
        "code": "stress_alert",  # This must match your Event Code in Blynk
        "description": f"Kid Stressed! HR: {hr_value}bpm, GSR: {gsr_value:.1f}"
    }
    try:
        requests.get(BLYNK_EVENT_URL, params=params, timeout=5)
    except Exception as e:
        print(f"Alert Failed: {e}")

# -----------------------------
# 4. SENSOR THREADS (Simulated)
# -----------------------------
class SensorManager:
    def __init__(self, state):
        self.state = state
        self.running = True
        
    def start(self):
        threading.Thread(target=self.temp_loop, daemon=True).start()
        threading.Thread(target=self.gsr_loop, daemon=True).start()
        threading.Thread(target=self.pulse_loop, daemon=True).start()

    def temp_loop(self):
        while self.running:
            # Normal temp
            self.state.update(temp_c=37.0 + random.uniform(-0.2, 0.2))
            time.sleep(1)

    def gsr_loop(self):
        t0 = time.time()
        while self.running:
            t = time.time() - t0
            # Logic: Relaxed (1.2) normally, Stressed (3.5) between 30s-45s
            is_stressed = (int(t) % 60) in range(30, 45)
            val = 3.5 if is_stressed else 1.2
            self.state.update(gsr_v=val + random.uniform(-0.1, 0.1))
            time.sleep(0.2)

    def pulse_loop(self):
        t0 = time.time()
        total_beats = 0
        last_beat_time = 0
        while self.running:
            t = time.time() - t0
            # Logic: 75 BPM normally, 120 BPM when stressed
            is_stressed = (int(t) % 60) in range(30, 45)
            target_bpm = 120 if is_stressed else 75
            
            interval = 60.0 / target_bpm
            if time.time() - last_beat_time >= interval:
                total_beats += 1
                last_beat_time = time.time()
                self.state.update(beat_counter=total_beats)
            time.sleep(0.01)

# -----------------------------
# 5. MAIN LOGIC LOOP
# -----------------------------
def main():
    if "PASTE" in BLYNK_TOKEN:
        print("ERROR: Please paste your Auth Token first!")
        return

    state = SharedState()
    sensors = SensorManager(state)
    sensors.start()

    print(f"--- Simulation Started on {BLYNK_SERVER} ---")
    print("Wait 30 seconds for the 'Stress' simulation cycle...")

    window_start = time.time()
    last_beat_count = 0
    
    # Flag to prevent spamming notifications
    was_already_stressed = False 

    while True:
        if time.time() - window_start >= AGG_WINDOW_SEC:
            snap = state.snapshot()
            
            # Calculate Values
            hr_bpm = int((snap.beat_counter - last_beat_count) * (60 / AGG_WINDOW_SEC))
            last_beat_count = snap.beat_counter
            
            # Detect Stress
            is_stressed = (hr_bpm > 100 or snap.gsr_v > 2.5)
            status_text = "Stressed" if is_stressed else "Relaxed"

            # Send Data to Dashboard
            blynk_send_data(snap.temp_c, hr_bpm, snap.gsr_v, status_text)
            print(f"Data: HR={hr_bpm} GSR={snap.gsr_v:.1f} Status={status_text}")

            # --- ALERT LOGIC ---
            if is_stressed and not was_already_stressed:
                # Rising Edge: Just became stressed -> SEND ALERT
                trigger_notification(hr_bpm, snap.gsr_v)
                was_already_stressed = True
            
            elif not is_stressed:
                # Falling Edge: Relaxed again -> Reset flag
                was_already_stressed = False

            window_start = time.time()
        
        time.sleep(0.1)

if __name__ == "__main__":
    main()