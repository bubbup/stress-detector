import bluetooth
import RPi.GPIO as GPIO
import pygame
import os

# --- CONFIG ---
LED_PIN = 17
MUSIC_FILE = "calm_music.mp3"  

# --- SETUP GPIO ---
GPIO.setmode(GPIO.BCM)
GPIO.setup(LED_PIN, GPIO.OUT)
GPIO.output(LED_PIN, GPIO.LOW) 

# --- SETUP MUSIC ---
pygame.mixer.init()
try:
    if os.path.exists(MUSIC_FILE):
        pygame.mixer.music.load(MUSIC_FILE)
        print("🎵 Music Loaded")
    else:
        print("⚠️ Music file not found!")
except Exception as e:
    print(f"⚠️ Music Error: {e}")

# --- BLUETOOTH SERVER ---
server_sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
server_sock.bind(("", bluetooth.PORT_ANY))
server_sock.listen(1)

port = server_sock.getsockname()[1]

print(f"🔵 Listening on RFCOMM channel {port}...")
print("Ready for: MUSIC_ON, MUSIC_OFF, LED_ON, LED_OFF")

while True:
    print("⏳ Waiting for connection...")
    client_sock, client_info = server_sock.accept()
    print(f"✅ Accepted connection from {client_info}")

    try:
        while True:
            # Receive data (buffer size 1024)
            data = client_sock.recv(1024)
            if not data:
                break
            
            # Decode and clean (remove \n)
            raw_msg = data.decode('utf-8').strip()
            
            # Handle multiple commands if they arrive together (e.g. "LED_ON\nMUSIC_ON")
            commands = raw_msg.split('\n')
            
            for command in commands:
                command = command.strip()
                if not command: continue
                
                print(f"📩 Cmd: {command}")

                if command == "MUSIC_ON":
                    print("🎵 Playing Music")
                    if not pygame.mixer.music.get_busy():
                        pygame.mixer.music.play(-1) # Loop
                
                elif command == "MUSIC_OFF":
                    print("🔇 Stopping Music")
                    pygame.mixer.music.stop()

                elif command == "LED_ON":
                    print("💡 LED ON")
                    GPIO.output(LED_PIN, GPIO.HIGH)

                elif command == "LED_OFF":
                    print("🌑 LED OFF")
                    GPIO.output(LED_PIN, GPIO.LOW)

    except OSError:
        print("⚠️ Connection Lost")
    
    # Clean up client but keep server running for next time
    client_sock.close()

# (This part is unreachable in this loop, but good practice)
server_sock.close()
GPIO.cleanup()
