"""
FINAL PRODUCTION SCRIPT: IoT Stress Detector
Run this on Raspberry Pi.

It combines:
1. Real-time Sensor Readings (GSR, Pulse, Temp)
2. Signal Processing (Voltage -> Siemens, Pulse -> IBI)
3. AI Inference (Random Forest Model)
"""

import time
import joblib
import pandas as pd
import numpy as np
import board
import busio
import glob
from mpu6050 import mpu6050
import adafruit_ads1x15.ads1115 as ADS_DEVICE
from adafruit_ads1x15.analog_in import AnalogIn
import adafruit_ads1x15.ads1x15 as ADS

# --- CONFIGURATION ---
MODEL_FILE = "stress_model_all_subjects.joblib"
# Adjust these thresholds for your Pulse Sensor
PULSE_DIFF_TRIGGER = 0.04 # Volts (Trigger if signal jumps this much above average)
MIN_IBI = 0.3          # Seconds (Max 200 BPM)
MAX_IBI = 1.5          # Seconds (Min 40 BPM)

class RealTimePeakDetector:
    """
    detects heartbeats using a Dynamic Threshold (AC Coupling).
    Adapts to the DC offset (e.g., 1.6V) automatically.
    """
    def __init__(self):
        self.last_peak_time = time.time()
        self.last_ibi = None
        self.in_peak = False
        self.last_beat_timestamp = time.time()
        self.running_mean = 1.65 # Approximate starting DC level (will adapt)
        self.alpha = 0.05        # How fast the average follows the signal (0.01-0.1)

    def update(self, voltage):
        now = time.time()
        
        # 1. Update Running Mean (Holt-Winters / Exponential Moving Average)
        # This keeps track of the "Center" of the waveform
        self.running_mean = (1.0 - self.alpha) * self.running_mean + (self.alpha * voltage)
        
        # 2. Dynamic Threshold Check
        # Beat = Voltage is significantly above the average
        threshold = self.running_mean + PULSE_DIFF_TRIGGER
        
        if voltage > threshold and not self.in_peak:
            # RISING EDGE
            self.in_peak = True
            
            ibi = now - self.last_peak_time
            if MIN_IBI < ibi < MAX_IBI:
                self.last_ibi = ibi
                self.last_peak_time = now
                self.last_beat_timestamp = now
                return self.last_ibi
                
        elif voltage < (self.running_mean + (PULSE_DIFF_TRIGGER/2)) and self.in_peak:
            # FALLING EDGE (Signal dropped back near average)
            self.in_peak = False
            
        return None

def read_temp_raw():
    """Read raw temperature data from DS18B20 sensor file"""
    try:
        base_dir = '/sys/bus/w1/devices/'
        folder_list = glob.glob(base_dir + '28*')
        if not folder_list: return None
        device_folder = folder_list[0]
        device_file = device_folder + '/w1_slave'
        with open(device_file, 'r') as f:
            lines = f.readlines()
        return lines
    except Exception:
        return None

def read_temp():
    """Parse and return temperature in Celsius from DS18B20"""
    try:
        lines = read_temp_raw()
        if not lines: return 34.0 # Default fallback if sensor missing
        
        # Check if reading is valid (CRC check)
        while lines[0].strip()[-3:] != 'YES':
            time.sleep(0.2)
            lines = read_temp_raw()
            if not lines: return 34.0
        
        # Extract temperature value
        equals_pos = lines[1].find('t=')
        if equals_pos != -1:
            temp_string = lines[1][equals_pos+2:]
            temp_c = float(temp_string) / 1000.0
            return temp_c
    except Exception:
        return 34.0 # Default fallback

def voltage_to_siemens(voltage_volts):
    """Converts Grove GSR Voltage to microSiemens"""
    if abs(voltage_volts - 2.5) < 0.01: return 0.0
    grove_adc = (voltage_volts / 5.0) * 1024.0
    resistance_ohms = ((1024 + 2 * grove_adc) * 10000) / (512 - grove_adc)
    if resistance_ohms <= 0: return 0.0
    return (1.0 / resistance_ohms) * 1e6

def load_ai_model():
    print("Loading AI Brain...")
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        model_path = os.path.join(current_dir, MODEL_FILE)
        clf = joblib.load(model_path)
        print("Model Loaded Successfully!")
        return clf
    except Exception as e:
        print(f"ERROR: Could not load {MODEL_FILE}. {e}")
        return None

def main():
    # 1. Setup AI
    model = load_ai_model()
    peak_detector = RealTimePeakDetector()
    if not model: return

    print("\n--- STARTING LIVE STRESS DETECTION ---")
    print("Waiting for sensors...")
    
    # 2. Setup Sensors
    i2c = busio.I2C(board.SCL, board.SDA)
    
    # ADS1115 (GSR + Pulse)
    try:
        ads = ADS_DEVICE.ADS1115(i2c)
        gsr_channel = AnalogIn(ads, 0)   # Pin A0
        pulse_channel = AnalogIn(ads, 1) # Pin A1
        print("SUCCESS: ADS1115 (GSR/Pulse) connected.")
    except Exception as e:
        print(f"ERROR: ADS1115 not found. {e}")
        return

    # MPU6050 (Optional - for logs only)
    try:
        mpu = mpu6050(0x68)
        print("SUCCESS: MPU6050 connected.")
    except Exception:
        print("WARNING: MPU6050 not found (Not critical for AI).")

    try:
        while True:
            # --- REAL SENSOR READS ---
            try:
                # 1. Read Analog voltages
                pulse_v = pulse_channel.voltage
                gsr_v = gsr_channel.voltage
                
                # 2. Read Temp (DS18B20)
                real_temp = read_temp()
                temp_c = real_temp if real_temp is not None else 34.0
                
            except OSError:
                print(">>> Sensor I/O Error. Retrying...")
                time.sleep(0.1)
                continue
            # --------------------------------------------------

            # 3. Process Signals
            gsr_uS = voltage_to_siemens(gsr_v)
            peak_detector.update(pulse_v) # Update detector state

            # Check for Signal Timeout (No beat for > 2 seconds)
            time_since_beat = time.time() - peak_detector.last_beat_timestamp
            
            if time_since_beat > 2.0 or peak_detector.last_ibi is None:
                # NO SIGNAL
                print(f"GSR: {gsr_uS:.1f}uS | Pulse: --- | Temp: {temp_c:.1f}C || ⏳ WAITING FOR HEARTBEAT...")
                time.sleep(0.1)
                continue

            # VALID SIGNAL -> PREDICT
            current_ibi = peak_detector.last_ibi

            # 4. AI Prediction
            input_data = pd.DataFrame([{
                'GSR': gsr_uS,
                'Temp': temp_c,
                'IBI': current_ibi
            }])
            
            pred_label = model.predict(input_data)[0]
            pred_prob = model.predict_proba(input_data)[0][pred_label]
            
            status = "🔴 STRESS" if pred_label == 1 else "🟢 RELAXED"
            
            # 5. Output
            print(f"GSR: {gsr_uS:.1f}uS | IBI: {current_ibi:.2f}s | Temp: {temp_c:.1f}C || {status} ({pred_prob*100:.0f}%)")
            
            time.sleep(0.1)

    except KeyboardInterrupt:
        print("\nStopping...")

if __name__ == "__main__":
    main()