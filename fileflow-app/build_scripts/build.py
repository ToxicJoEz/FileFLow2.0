import os
import subprocess
import sys

def build():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ui_dir = os.path.join(base_dir, 'ui')

    print("[1/2] Building Vite React frontend...")
    subprocess.run(["npm", "run", "build"], cwd=ui_dir, shell=True, check=True)

    print("[2/2] Packing Python app with PyInstaller...")
    pyinstaller_cmd = [
        "pyinstaller",
        "--noconsole",
        "--onedir",
        "--name=FileFlow",
        "--icon=assets/icon.ico",
        "--add-data=ui/dist;ui/dist",
        "--add-data=engine;engine",
        "--add-data=assets;assets",
        "--clean",
        "-y",
        "main.py"
    ]
    print(f"Running: {' '.join(pyinstaller_cmd)}")
    subprocess.run(pyinstaller_cmd, cwd=base_dir, check=True)
    print("\n[SUCCESS] Build complete! Executable located at: fileflow-app/dist/FileFlow/FileFlow.exe")

if __name__ == "__main__":
    build()
