"""
IoT Stress Detector - Inference Script
Run this on your Raspberry Pi.

Requirements:
    pip install pandas scikit-learn joblib numpy
"""

import os
import joblib

import pandas as pd
import numpy as np
import time

# --- Configuration ---
MODEL_FILE = "stress_model_all_subjects.joblib"

# --- Load the AI Brain ---
print("Loading AI Model...")
try:
    # Get absolute path relative to this script
    script_dir = os.path.dirname(os.path.abspath(__file__))
    model_path = os.path.join(script_dir, MODEL_FILE)
    
    clf = joblib.load(model_path)
    print(f"SUCCESS: Loaded {MODEL_FILE}")
except Exception as e:
    print(f"ERROR: Could not load model. Make sure {MODEL_FILE} is in the same folder!")
    print(f"Details: {e}")
    exit()

def get_ai_prediction(gsr_microsiemens, temp_celsius, ibi_seconds):
    """
    Takes raw sensor values and asks the AI Model: "Is this stress?"
    """
    # 1. Prepare Input (The model expects a DataFrame with columns: ['GSR', 'Temp', 'IBI'])
    # Note: Column names MUST match the training data exactly!
    input_data = pd.DataFrame([{
        'GSR': gsr_microsiemens,
        'Temp': temp_celsius,
        'IBI': ibi_seconds
    }])
    
    # 2. Predict (0 = Baseline, 1 = Stress)
    prediction = clf.predict(input_data)[0]
    probability = clf.predict_proba(input_data)[0] # e.g. [0.1, 0.9] means 90% Stress
    
    return prediction, probability

def main():
    print("\n--- Starting Stress Detection Demo ---")
    print("Simulating sensor data (Replace this loop with your real sensors!)...\n")
    
    # --- MOCK DATA LOOP ---
    # Here are some fake values to test the model
    test_cases = [
        # Values from WESAD Baseline (Relaxed)
        {'GSR': 2.5, 'Temp': 33.5, 'IBI': 0.85}, # Slow heart, low sweat
        {'GSR': 1.0, 'Temp': 34.0, 'IBI': 0.90}, 
        
        # Values from WESAD Stress (Stressed)
        {'GSR': 15.0, 'Temp': 31.5, 'IBI': 0.55}, # Fast heart, high sweat, cold hands
        {'GSR': 12.0, 'Temp': 32.0, 'IBI': 0.60},
    ]
    
    for i, data in enumerate(test_cases):
        time.sleep(1) # Simulate waiting for sensors
        
        # Unpack values
        current_gsr = data['GSR']
        current_temp = data['Temp']
        current_ibi = data['IBI']
        
        # PREDICT
        label, prob = get_ai_prediction(current_gsr, current_temp, current_ibi)
        
        # INTERPRET
        status = "🔴 STRESS!" if label == 1 else "🟢 Relaxed"
        confidence = prob[label] * 100
        
        print(f"Reading {i+1}: IBI={current_ibi:.2f}s, GSR={current_gsr:.2f}uS, Temp={current_temp:.2f}C")
        print(f" -> AI Verdict: {status} ({confidence:.1f}% confidence)\n")

if __name__ == "__main__":
    main()
