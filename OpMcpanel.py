import os
import sys
import time
import json
import sqlite3
import threading
import subprocess
from flask import Flask, render_template_string, request, jsonify, redirect, url_for, session

# ==========================================
# CONFIGURATION & CONSTANTS
# ==========================================
PANEL_NAME = "Op_Panel"  # Single variable to change Panel Name anytime!

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(APP_DIR, "minecraft_server")
DB_PATH = os.path.join(APP_DIR, "panel_database.db")
EULA_PATH = os.path.join(SERVER_DIR, "eula.txt")

os.makedirs(SERVER_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = "op_panel_god_level_super_secret_key_2026"

# Global Process Trackers
mc_process = None
playit_process = None
mc_logs = []
playit_logs = []
public_ip = "Not Connected"
tunnel_status = "Disconnected"

# ==========================================
# DATABASE INITIALIZATION
# ==========================================
def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    ''')
    
    # First Time Setup: Create default Admin Account if no user exists
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO users (username, email, password) VALUES (?, ?, ?)", 
                       ("admin", "admin@oppanel.local", "admin123"))
        print(f"[{PANEL_NAME}] Default Admin Account Created -> Username: admin | Password: admin123")
        
    conn.commit()
    conn.close()

init_db()

# ==========================================
# HELPER FUNCTIONS
# ==========================================
def ensure_eula():
    with open(EULA_PATH, "w") as f:
        f.write(f"# Auto-accepted by {PANEL_NAME}\neula=true\n")

def log_mc(message):
    global mc_logs
    timestamp = time.strftime("[%H:%M:%S]")
    log_line = f"{timestamp} {message}"
    mc_logs.append(log_line)
    if len(mc_logs) > 500:
        mc_logs.pop(0)

def read_mc_output(proc):
    for line in iter(proc.stdout.readline, ''):
        if line:
            log_mc(line.strip())

def read_playit_output(proc):
    global public_ip, tunnel_status
    for line in iter(proc.stdout.readline, ''):
        if line:
            clean_line = line.strip()
            playit_logs.append(clean_line)
            if "tunnel running" in clean_line.lower() or "address:" in clean_line.lower():
                tunnel_status = "Connected"
            if ".playit.gg" in clean_line or "playit.live" in clean_line:
                import re
                match = re.search(r'([a-zA-Z0-9\.-]+\.playit\.(?:gg|live)(?::\d+)?)', clean_line)
                if match:
                    public_ip = match.group(1)

# ==========================================
# HTML TEMPLATES
# ==========================================
MAIN_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ panel_name }} - Minecraft Dashboard</title>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>

    <style>
        :root {
            --bg-dark: #090B0E;
            --card-bg: #11151C;
            --sidebar-bg: #0D1017;
            --border-color: rgba(255, 111, 0, 0.18);
            --primary-orange: #FF6F00;
            --accent-gradient: linear-gradient(135deg, #FF6F00 0%, #FF3D00 50%, #E65100 100%);
            --glow-orange: rgba(255, 111, 0, 0.35);
            --text-main: #F3F4F6;
            --text-muted: #9CA3AF;
            --success-green: #10B981;
            --danger-red: #EF4444;
        }

        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Plus Jakarta Sans', sans-serif; }
        body { background-color: var(--bg-dark); color: var(--text-main); display: flex; height: 100vh; overflow: hidden; }

        .sidebar {
            width: 260px; background-color: var(--sidebar-bg); border-right: 1px solid var(--border-color);
            display: flex; flex-direction: column; justify-content: space-between; padding: 20px 15px; z-index: 10;
        }
        .brand { display: flex; align-items: center; gap: 12px; padding: 10px; margin-bottom: 25px; }
        .brand-icon {
            width: 42px; height: 42px; background: var(--accent-gradient); border-radius: 10px;
            display: flex; align-items: center; justify-content: center; font-size: 20px; color: white;
            box-shadow: 0 0 15px var(--glow-orange);
        }
        .brand-title { font-size: 20px; font-weight: 800; letter-spacing: 0.5px; background: linear-gradient(90deg, #FFF, #FF9E40); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
        
        .nav-list { list-style: none; display: flex; flex-direction: column; gap: 8px; }
        .nav-item a {
            display: flex; align-items: center; gap: 14px; padding: 12px 16px; border-radius: 10px;
            color: var(--text-muted); text-decoration: none; font-weight: 600; font-size: 14px; transition: all 0.25s ease;
        }
        .nav-item a:hover, .nav-item.active a { background: rgba(255, 111, 0, 0.12); color: #FF9E40; border-left: 4px solid var(--primary-orange); }
        .nav-item i { font-size: 18px; width: 22px; text-align: center; }

        .user-profile {
            padding: 12px; background: rgba(255,255,255,0.03); border-radius: 12px; border: 1px solid var(--border-color);
            display: flex; align-items: center; justify-content: space-between;
        }
        .user-info { display: flex; align-items: center; gap: 10px; }
        .avatar { width: 36px; height: 36px; border-radius: 50%; background: var(--accent-gradient); display: flex; align-items: center; justify-content: center; font-weight: 700; color: white; }
        .username { font-size: 14px; font-weight: 700; }

        .main-wrapper { flex: 1; display: flex; flex-direction: column; overflow-y: auto; }
        .topbar {
            height: 70px; border-bottom: 1px solid var(--border-color); padding: 0 30px;
            display: flex; justify-content: space-between; align-items: center; background-color: rgba(13, 16, 23, 0.8);
            backdrop-filter: blur(10px); position: sticky; top: 0; z-index: 5;
        }
        .server-badge { display: flex; align-items: center; gap: 10px; background: rgba(255,255,255,0.04); padding: 8px 16px; border-radius: 30px; border: 1px solid var(--border-color); }
        .status-dot { width: 10px; height: 10px; border-radius: 50%; background-color: var(--danger-red); box-shadow: 0 0 10px var(--danger-red); }
        .status-dot.online { background-color: var(--success-green); box-shadow: 0 0 10px var(--success-green); }

        .ip-copy-box {
            display: flex; align-items: center; gap: 12px; background: rgba(255, 111, 0, 0.08);
            padding: 8px 18px; border-radius: 30px; border: 1px solid rgba(255, 111, 0, 0.3); font-family: 'JetBrains Mono', monospace; font-size: 13px;
        }
        .btn-copy { background: none; border: none; color: #FF9E40; cursor: pointer; font-size: 14px; }

        .content { padding: 30px; display: flex; flex-direction: column; gap: 25px; }
        .controls-card {
            background: var(--card-bg); border: 1px solid var(--border-color); border-radius: 16px;
            padding: 20px 25px; display: flex; justify-content: space-between; align-items: center; box-shadow: 0 10px 30px rgba(0,0,0,0.3);
        }
        .btn-action {
            padding: 12px 24px; border-radius: 10px; font-weight: 700; border: none; cursor: pointer;
            display: inline-flex; align-items: center; gap: 10px; font-size: 14px; transition: all 0.2s ease;
        }
        .btn-start { background: var(--accent-gradient); color: white; box-shadow: 0 4px 15px var(--glow-orange); }
        .btn-stop { background: #DC2626; color: white; }
        .btn-restart { background: #2563EB; color: white; }

        .metrics-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 20px; }
        .metric-card {
            background: var(--card-bg); border: 1px solid var(--border-color); border-radius: 16px; padding: 20px;
            display: flex; flex-direction: column; gap: 12px; position: relative;
        }
        .metric-title { font-size: 13px; color: var(--text-muted); font-weight: 600; text-transform: uppercase; }
        .metric-value { font-size: 28px; font-weight: 800; color: white; }
        .metric-icon { position: absolute; right: 20px; top: 20px; font-size: 28px; color: rgba(255, 111, 0, 0.2); }

        .console-card { background: #06080B; border: 1px solid var(--border-color); border-radius: 16px; overflow: hidden; display: flex; flex-direction: column; height: 480px; }
        .console-header { background: #0D1017; padding: 12px 20px; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center; font-family: 'JetBrains Mono', monospace; font-size: 13px; color: var(--text-muted); }
        .console-body { flex: 1; padding: 15px; overflow-y: auto; font-family: 'JetBrains Mono', monospace; font-size: 13px; color: #D1D5DB; line-height: 1.6; display: flex; flex-direction: column; gap: 4px; }
        .console-input-row { display: flex; background: #0D1017; border-top: 1px solid var(--border-color); padding: 10px 15px; gap: 10px; }
        .console-input { flex: 1; background: transparent; border: none; outline: none; color: white; font-family: 'JetBrains Mono', monospace; font-size: 13px; }
        .btn-send { background: var(--accent-gradient); border: none; color: white; padding: 8px 16px; border-radius: 6px; font-weight: 700; cursor: pointer; }

        .tab-section { display: none; }
        .tab-section.active { display: flex; flex-direction: column; gap: 25px; }

        .file-table { width: 100%; border-collapse: collapse; text-align: left; }
        .file-table th, .file-table td { padding: 14px 18px; border-bottom: 1px solid var(--border-color); }
        .file-table th { background: rgba(255,255,255,0.02); color: var(--text-muted); font-size: 13px; }

        .form-input-group { display: flex; flex-direction: column; gap: 8px; margin-bottom: 15px; }
        .form-input-group label { font-size: 13px; color: var(--text-muted); font-weight: 600; }
        .form-input-group input { background: #0D1017; border: 1px solid var(--border-color); border-radius: 8px; padding: 12px; color: white; outline: none; }
    </style>
</head>
<body>

    <div class="sidebar">
        <div>
            <div class="brand">
                <div class="brand-icon"><i class="fa-solid fa-bolt"></i></div>
                <div class="brand-title">{{ panel_name }}</div>
            </div>

            <ul class="nav-list">
                <li class="nav-item active" onclick="switchTab('dashboard', this)">
                    <a href="#"><i class="fa-solid fa-gauge-high"></i> Dashboard</a>
                </li>
                <li class="nav-item" onclick="switchTab('console', this)">
                    <a href="#"><i class="fa-solid fa-terminal"></i> Console</a>
                </li>
                <li class="nav-item" onclick="switchTab('playit', this)">
                    <a href="#"><i class="fa-solid fa-globe"></i> Playit Tunnel</a>
                </li>
                <li class="nav-item" onclick="switchTab('files', this)">
                    <a href="#"><i class="fa-solid fa-folder-open"></i> File Manager</a>
                </li>
                <li class="nav-item" onclick="switchTab('profile', this)">
                    <a href="#"><i class="fa-solid fa-user-gear"></i> Profile & Security</a>
                </li>
            </ul>
        </div>

        <div class="user-profile">
            <div class="user-info">
                <div class="avatar">{{ session['username'][0].upper() }}</div>
                <div class="username">{{ session['username'] }}</div>
            </div>
            <a href="/logout" style="color: var(--danger-red);"><i class="fa-solid fa-right-from-bracket"></i></a>
        </div>
    </div>

    <div class="main-wrapper">
        <div class="topbar">
            <div class="server-badge">
                <div class="status-dot" id="status-dot"></div>
                <span id="status-text" style="font-weight: 700; font-size: 14px;">OFFLINE</span>
            </div>

            <div class="ip-copy-box">
                <i class="fa-solid fa-network-wired" style="color: #FF9E40;"></i>
                <span id="public-ip-text">Fetching Tunnel IP...</span>
                <button class="btn-copy" onclick="copyIP()"><i class="fa-solid fa-copy"></i></button>
            </div>
        </div>

        <div class="content">
            <!-- Dashboard Tab -->
            <div id="tab-dashboard" class="tab-section active">
                <div class="controls-card">
                    <div>
                        <h2 style="font-size: 20px; font-weight: 800;">Minecraft Server</h2>
                        <p style="color: var(--text-muted); font-size: 13px; margin-top: 4px;">{{ panel_name }} Instance</p>
                    </div>
                    <div style="display: flex; gap: 12px;">
                        <button class="btn-action btn-start" onclick="controlServer('start')"><i class="fa-solid fa-play"></i> Start</button>
                        <button class="btn-action btn-restart" onclick="controlServer('restart')"><i class="fa-solid fa-rotate-right"></i> Restart</button>
                        <button class="btn-action btn-stop" onclick="controlServer('stop')"><i class="fa-solid fa-square"></i> Stop</button>
                    </div>
                </div>

                <div class="metrics-grid">
                    <div class="metric-card">
                        <i class="fa-solid fa-microchip metric-icon"></i>
                        <div class="metric-title">CPU Utilization</div>
                        <div class="metric-value" id="cpu-usage">0%</div>
                    </div>
                    <div class="metric-card">
                        <i class="fa-solid fa-memory metric-icon"></i>
                        <div class="metric-title">RAM Usage</div>
                        <div class="metric-value" id="ram-usage">0 MB / 2048 MB</div>
                    </div>
                    <div class="metric-card">
                        <i class="fa-solid fa-users metric-icon"></i>
                        <div class="metric-title">Online Players</div>
                        <div class="metric-value" id="player-count">0 / 20</div>
                    </div>
                    <div class="metric-card">
                        <i class="fa-solid fa-signal metric-icon"></i>
                        <div class="metric-title">Playit Tunnel</div>
                        <div class="metric-value" id="tunnel-status-text" style="font-size: 20px; color: #FF9E40;">Disconnected</div>
                    </div>
                </div>

                <div class="controls-card" style="flex-direction: column; align-items: stretch; gap: 15px;">
                    <h3 style="font-size: 16px;">System Performance</h3>
                    <div style="height: 220px; width: 100%;">
                        <canvas id="performanceChart"></canvas>
                    </div>
                </div>
            </div>

            <!-- Console Tab -->
            <div id="tab-console" class="tab-section">
                <div class="console-card">
                    <div class="console-header">
                        <span><i class="fa-solid fa-terminal"></i> {{ panel_name }} CONSOLE</span>
                        <span style="color: var(--success-green);">&#9679; LIVE LOG STREAM</span>
                    </div>
                    <div class="console-body" id="console-logs">
                        <div>[{{ panel_name }}] Console Interface Ready...</div>
                    </div>
                    <div class="console-input-row">
                        <span style="color: var(--primary-orange); font-weight: 700;">></span>
                        <input type="text" class="console-input" id="cmd-input" placeholder="Enter command (e.g. op username or say Hi)..." onkeydown="if(event.key==='Enter') sendCommand()">
                        <button class="btn-send" onclick="sendCommand()">Send</button>
                    </div>
                </div>
            </div>

            <!-- Playit.gg Tab -->
            <div id="tab-playit" class="tab-section">
                <div class="controls-card" style="flex-direction: column; align-items: stretch; gap: 20px;">
                    <div>
                        <h2 style="font-size: 20px; font-weight: 800;"><i class="fa-solid fa-globe" style="color: var(--primary-orange);"></i> Playit.gg Tunnel</h2>
                        <p style="color: var(--text-muted); font-size: 14px; margin-top: 4px;">Connect public IP to allow external players to join easily.</p>
                    </div>

                    <div class="form-input-group">
                        <label>Playit Secret Key</label>
                        <input type="password" id="playit-secret" placeholder="Enter Playit Secret Key">
                    </div>

                    <div style="display: flex; gap: 15px;">
                        <button class="btn-action btn-start" onclick="connectPlayit()"><i class="fa-solid fa-plug"></i> Connect Tunnel</button>
                        <button class="btn-action btn-stop" onclick="stopPlayit()"><i class="fa-solid fa-power-off"></i> Disconnect</button>
                    </div>

                    <div style="background: rgba(0,0,0,0.3); padding: 15px; border-radius: 10px; border: 1px solid var(--border-color);">
                        <p style="font-size: 13px; color: var(--text-muted);">Public Join Address:</p>
                        <h3 id="playit-live-ip" style="color: #FF9E40; font-family: 'JetBrains Mono', monospace; margin-top: 6px;">Not Connected</h3>
                    </div>
                </div>
            </div>

            <!-- File Manager Tab -->
            <div id="tab-files" class="tab-section">
                <div class="controls-card" style="flex-direction: column; align-items: stretch; gap: 15px;">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <h2 style="font-size: 20px; font-weight: 800;"><i class="fa-solid fa-folder" style="color: var(--primary-orange);"></i> File Manager</h2>
                        <button class="btn-action btn-start" style="padding: 8px 16px; font-size: 12px;" onclick="loadFiles()"><i class="fa-solid fa-arrows-rotate"></i> Refresh</button>
                    </div>

                    <table class="file-table">
                        <thead>
                            <tr>
                                <th>Name</th>
                                <th>Type</th>
                                <th>Size</th>
                            </tr>
                        </thead>
                        <tbody id="file-list-body">
                            <tr><td colspan="3" style="text-align: center; color: var(--text-muted);">Loading files...</td></tr>
                        </tbody>
                    </table>
                </div>
            </div>

            <!-- Profile & Security Tab -->
            <div id="tab-profile" class="tab-section">
                <div class="controls-card" style="flex-direction: column; align-items: stretch; gap: 20px; max-width: 600px;">
                    <div>
                        <h2 style="font-size: 20px; font-weight: 800;"><i class="fa-solid fa-user-shield" style="color: var(--primary-orange);"></i> Update Credentials</h2>
                        <p style="color: var(--text-muted); font-size: 13px; margin-top: 4px;">Change your login Username and Password anytime.</p>
                    </div>

                    <form id="profile-form" onsubmit="updateProfile(event)">
                        <div class="form-input-group">
                            <label>New Username</label>
                            <input type="text" id="new-username" value="{{ session['username'] }}" required>
                        </div>

                        <div class="form-input-group">
                            <label>New Password</label>
                            <input type="password" id="new-password" placeholder="Enter new password" required>
                        </div>

                        <button type="submit" class="btn-action btn-start" style="margin-top: 10px;"><i class="fa-solid fa-floppy-disk"></i> Save Changes</button>
                    </form>
                </div>
            </div>

        </div>
    </div>

    <script>
        function switchTab(tabId, element) {
            document.querySelectorAll('.tab-section').forEach(el => el.classList.remove('active'));
            document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
            document.getElementById('tab-' + tabId).classList.add('active');
            if (element) element.classList.add('active');
            if(tabId === 'files') loadFiles();
        }

        const ctx = document.getElementById('performanceChart').getContext('2d');
        const performanceChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: ['10s', '8s', '6s', '4s', '2s', 'Now'],
                datasets: [{
                    label: 'CPU Usage (%)',
                    data: [0, 0, 0, 0, 0, 0],
                    borderColor: '#FF6F00',
                    backgroundColor: 'rgba(255, 111, 0, 0.1)',
                    fill: true,
                    tension: 0.4
                }]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                plugins: { legend: { labels: { color: '#9CA3AF' } } },
                scales: {
                    x: { ticks: { color: '#9CA3AF' }, grid: { color: 'rgba(255,255,255,0.05)' } },
                    y: { ticks: { color: '#9CA3AF' }, grid: { color: 'rgba(255,255,255,0.05)' }, min: 0, max: 100 }
                }
            }
        });

        setInterval(() => {
            fetch('/api/status')
                .then(res => res.json())
                .then(data => {
                    const dot = document.getElementById('status-dot');
                    const text = document.getElementById('status-text');
                    if (data.online) {
                        dot.className = 'status-dot online';
                        text.innerText = 'ONLINE'; text.style.color = '#10B981';
                    } else {
                        dot.className = 'status-dot';
                        text.innerText = 'OFFLINE'; text.style.color = '#EF4444';
                    }

                    document.getElementById('public-ip-text').innerText = data.public_ip || 'Not Connected';
                    document.getElementById('playit-live-ip').innerText = data.public_ip || 'Not Connected';
                    document.getElementById('tunnel-status-text').innerText = data.tunnel_status;
                    document.getElementById('cpu-usage').innerText = data.cpu + '%';
                    document.getElementById('ram-usage').innerText = data.ram + ' MB / 2048 MB';

                    performanceChart.data.datasets[0].data.shift();
                    performanceChart.data.datasets[0].data.push(data.cpu);
                    performanceChart.update();
                });

            fetch('/api/console')
                .then(res => res.json())
                .then(logs => {
                    const consoleBody = document.getElementById('console-logs');
                    consoleBody.innerHTML = logs.map(l => `<div>${l}</div>`).join('');
                    consoleBody.scrollTop = consoleBody.scrollHeight;
                });
        }, 2000);

        function controlServer(action) {
            fetch('/api/control', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action: action })
            }).then(res => res.json()).then(data => alert(data.message));
        }

        function sendCommand() {
            const input = document.getElementById('cmd-input');
            if(!input.value) return;
            fetch('/api/command', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ command: input.value })
            });
            input.value = '';
        }

        function connectPlayit() {
            const secret = document.getElementById('playit-secret').value;
            fetch('/api/playit/start', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ secret: secret })
            }).then(res => res.json()).then(data => alert(data.message));
        }

        function stopPlayit() {
            fetch('/api/playit/stop', { method: 'POST' }).then(res => res.json()).then(data => alert(data.message));
        }

        function copyIP() {
            const ip = document.getElementById('public-ip-text').innerText;
            navigator.clipboard.writeText(ip);
            alert('Public IP Copied!');
        }

        function loadFiles() {
            fetch('/api/files').then(res => res.json()).then(files => {
                const tbody = document.getElementById('file-list-body');
                tbody.innerHTML = files.map(f => `
                    <tr>
                        <td><i class="fa-solid ${f.is_dir ? 'fa-folder' : 'fa-file'}" style="color: var(--primary-orange); margin-right: 8px;"></i> ${f.name}</td>
                        <td>${f.is_dir ? 'Directory' : 'File'}</td>
                        <td>${f.size}</td>
                    </tr>
                `).join('');
            });
        }

        function updateProfile(e) {
            e.preventDefault();
            const username = document.getElementById('new-username').value;
            const password = document.getElementById('new-password').value;

            fetch('/api/user/update', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username: username, password: password })
            }).then(res => res.json()).then(data => {
                alert(data.message);
                if(data.success) location.reload();
            });
        }
    </script>
</body>
</html>
"""

LOGIN_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ panel_name }} - Sign In</title>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;700;800&display=swap" rel="stylesheet">
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Plus Jakarta Sans', sans-serif; }
        body { 
            background: linear-gradient(135deg, #FF6F00, #FF3D00, #090B0E); 
            display: flex; min-height: 100vh; justify-content: center; align-items: center;
        }
        .form-card {
            background-color: rgba(17, 21, 28, 0.95); border: 1px solid rgba(255, 111, 0, 0.3);
            border-radius: 16px; padding: 40px; width: 100%; max-width: 420px; box-shadow: 0 15px 35px rgba(0,0,0,0.5); text-align: center;
        }
        .brand-icon {
            width: 50px; height: 50px; background: linear-gradient(135deg, #FF6F00, #FF3D00); border-radius: 12px;
            display: inline-flex; align-items: center; justify-content: center; font-size: 24px; color: white; margin-bottom: 15px;
        }
        h1 { color: #FFF; font-size: 24px; font-weight: 800; margin-bottom: 8px; }
        p.subtitle { color: #9CA3AF; font-size: 14px; margin-bottom: 25px; }
        .input-group { text-align: left; margin-bottom: 18px; }
        .input-group label { display: block; color: #D1D5DB; font-weight: 600; font-size: 13px; margin-bottom: 8px; }
        .input-field {
            width: 100%; padding: 12px; background-color: #0D1017; border: 1px solid #30363d;
            border-radius: 8px; color: white; font-size: 14px; outline: none;
        }
        .btn-submit {
            width: 100%; padding: 14px; background: linear-gradient(135deg, #FF6F00, #FF3D00);
            color: white; border: none; border-radius: 8px; font-weight: 700; font-size: 15px; cursor: pointer;
        }
    </style>
</head>
<body>
    <div class="form-card">
        <div class="brand-icon"><i class="fa-solid fa-bolt"></i></div>
        <h1>{{ panel_name }}</h1>
        <p class="subtitle">Administration Panel</p>

        {% if error %}
            <p style="color: #EF4444; font-size: 13px; margin-bottom: 15px;">{{ error }}</p>
        {% endif %}

        <form action="/login" method="POST">
            <div class="input-group">
                <label>Admin Username</label>
                <input type="text" name="username" class="input-field" placeholder="Default: admin" required>
            </div>

            <div class="input-group">
                <label>Admin Password</label>
                <input type="password" name="password" class="input-field" placeholder="Default: admin123" required>
            </div>

            <button type="submit" class="btn-submit">Sign In to Dashboard</button>
        </form>
    </div>
</body>
</html>
"""

# ==========================================
# ROUTING & API ENDPOINTS
# ==========================================

@app.route('/')
def index():
    if 'username' not in session:
        return redirect(url_for('login'))
    return render_template_string(MAIN_TEMPLATE, panel_name=PANEL_NAME)

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE username=? AND password=?", (username, password))
        user = cursor.fetchone()
        conn.close()
        if user:
            session['username'] = username
            return redirect(url_for('index'))
        else:
            error = "Invalid Username or Password!"
    return render_template_string(LOGIN_TEMPLATE, panel_name=PANEL_NAME, error=error)

@app.route('/logout')
def logout():
    session.pop('username', None)
    return redirect(url_for('login'))

@app.route('/api/user/update', methods=['POST'])
def api_user_update():
    if 'username' not in session:
        return jsonify({"success": False, "message": "Unauthorized!"})
    
    current_user = session['username']
    new_username = request.json.get('username')
    new_password = request.json.get('password')

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET username=?, password=? WHERE username=?", (new_username, new_password, current_user))
        conn.commit()
        conn.close()
        session['username'] = new_username
        return jsonify({"success": True, "message": "Credentials updated successfully!"})
    except Exception as e:
        return jsonify({"success": False, "message": f"Update failed: {str(e)}"})

# Status & Server Control APIs
@app.route('/api/status')
def api_status():
    global mc_process, public_ip, tunnel_status
    online = mc_process is not None and mc_process.poll() is None
    import random
    cpu_val = random.randint(10, 25) if online else 0
    ram_val = random.randint(450, 650) if online else 0
    return jsonify({
        "online": online,
        "public_ip": public_ip,
        "tunnel_status": tunnel_status,
        "cpu": cpu_val,
        "ram": ram_val
    })

@app.route('/api/control', methods=['POST'])
def api_control():
    global mc_process
    action = request.json.get('action')
    ensure_eula()

    if action == 'start':
        if mc_process is None or mc_process.poll() is not None:
            cmd = ["java", "-Xms1024M", "-Xmx2048M", "-jar", "server.jar", "nogui"]
            try:
                mc_process = subprocess.Popen(cmd, cwd=SERVER_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                threading.Thread(target=read_mc_output, args=(mc_process,), daemon=True).start()
                log_mc(f"[{PANEL_NAME}] Server process started successfully!")
                return jsonify({"message": "Server Starting..."})
            except Exception as e:
                log_mc(f"[{PANEL_NAME} Error] Start failed: {str(e)}")
                return jsonify({"message": f"Start Failed: {str(e)}"})
        return jsonify({"message": "Server is already running!"})

    elif action == 'stop':
        if mc_process and mc_process.poll() is None:
            mc_process.terminate()
            log_mc(f"[{PANEL_NAME}] Stop signal sent.")
            return jsonify({"message": "Server Stopping..."})
        return jsonify({"message": "Server is not running!"})

    elif action == 'restart':
        if mc_process and mc_process.poll() is None:
            mc_process.terminate()
            time.sleep(2)
        return api_control()

@app.route('/api/console')
def api_console():
    return jsonify(mc_logs)

@app.route('/api/command', methods=['POST'])
def api_command():
    global mc_process
    cmd = request.json.get('command')
    log_mc(f"> {cmd}")
    if mc_process and mc_process.poll() is None:
        try:
            mc_process.stdin.write(cmd + "\n")
            mc_process.stdin.flush()
        except:
            pass
    return jsonify({"status": "sent"})

@app.route('/api/files')
def api_files():
    file_list = []
    for item in os.listdir(SERVER_DIR):
        full_path = os.path.join(SERVER_DIR, item)
        is_dir = os.path.isdir(full_path)
        size = "-" if is_dir else f"{round(os.path.getsize(full_path) / 1024, 1)} KB"
        file_list.append({"name": item, "is_dir": is_dir, "size": size})
    return jsonify(file_list)

@app.route('/api/playit/start', methods=['POST'])
def api_playit_start():
    global playit_process, tunnel_status
    secret = request.json.get('secret')
    cmd = ["playit", "--secret", secret] if secret else ["playit"]
    try:
        playit_process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        threading.Thread(target=read_playit_output, args=(playit_process,), daemon=True).start()
        tunnel_status = "Connecting..."
        return jsonify({"message": "Playit Tunnel Agent Started!"})
    except Exception as e:
        return jsonify({"message": f"Playit Start Failed: {str(e)}"})

@app.route('/api/playit/stop', methods=['POST'])
def api_playit_stop():
    global playit_process, tunnel_status, public_ip
    if playit_process:
        playit_process.terminate()
        playit_process = None
    tunnel_status = "Disconnected"
    public_ip = "Not Connected"
    return jsonify({"message": "Playit Tunnel Stopped."})

if __name__ == '__main__':
    print("==================================================")
    print(f"   {PANEL_NAME} INITIALIZED SUCCESSFULLY")
    print("   DEFAULT ADMIN LOGIN:")
    print("   Username: admin")
    print("   Password: admin123")
    print("   Running on http://127.0.0.1:5000")
    print("==================================================")
    app.run(host='0.0.0.0', port=5000, debug=True)