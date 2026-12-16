"""Check local batches and display a Windows notification window."""

from datetime import date, timedelta
import logging
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk

from app.extensions import db
from app.calendar import pharmacy_today
from app.models import Batch, Medicine, Settings


def schedule_expiry_check(home):
    if not getattr(sys, "frozen", False):
        return
    marker = home / "expiry-task-v1"
    executable = sys.executable.replace("'", "''")
    script = f"""
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'PharmacyInventory-Expiry-' + $identity.User.Value
$existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
if ($existing -and @($existing.Actions | Where-Object {{ $_.Execute -eq '{executable}' -and $_.Arguments -eq '--check-expiry' }}).Count -eq 1) {{ exit 0 }}
$trigger = @((New-ScheduledTaskTrigger -Daily -At '09:00'), (New-ScheduledTaskTrigger -AtLogOn -User $identity.Name))
$action = New-ScheduledTaskAction -Execute '{executable}' -Argument '--check-expiry'
$principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
"""
    powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=20)
        marker.touch()
    except (OSError, subprocess.SubprocessError):
        logging.exception("Could not register the offline expiry reminder")


def due_batch_count(app, today):
    with app.app_context():
        days = db.session.get(Settings, 1).near_expiry_days
        count = db.session.scalar(db.select(db.func.count(Batch.id)).where(
            Batch.quantity > 0, Batch.archived.is_(False), Batch.medicine.has(Medicine.archived.is_(False)),
            Batch.expiry_date >= today,
            Batch.expiry_date <= today + timedelta(days=days)
        ))
    return count, days


def show_expiry_notice(app, home):
    with app.app_context():
        today = pharmacy_today()
    marker = home / "last-expiry-notice"
    if marker.exists() and marker.read_text(encoding="ascii") == today.isoformat():
        return
    count, days = due_batch_count(app, today)
    if not count:
        return
    window = tk.Tk()
    window.title("Pharmacy Inventory · Expiry reminder")
    window.resizable(False, False)
    window.attributes("-topmost", True)
    tk.Label(window, text=f"{count} stocked batch(es) expire within {days} days.",
             font=("Segoe UI", 12), padx=22, pady=18).pack()
    tk.Label(window, text="Review Batches & expiry in Pharmacy Inventory.",
             font=("Segoe UI", 10), padx=22).pack()
    tk.Button(window, text="Dismiss", command=window.destroy, default="active").pack(pady=14)
    window.update_idletasks()
    window.wait_visibility()
    marker.write_text(today.isoformat(), encoding="ascii")
    window.after(25000, window.destroy)
    window.mainloop()
