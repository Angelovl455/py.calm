import os
import sys
import time
import datetime
import threading
import psutil
import customtkinter as ctk

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# Diccionario de Apps: Nombre amigable -> Nombre real del ejecutable (.exe)
APPS_CONFIG = {
    "WhatsApp": "WhatsApp.exe",
    "Discord": "Discord.exe",
    "Slack": "Slack.exe",
    "Spotify": "Spotify.exe",
    "Telegram": "Telegram.exe",
    "Teams": "Teams.exe"
}

class PyCalmApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("py.calm")
        self.geometry("480x600")
        self.resizable(False, False)

        # Diccionario para almacenar el estado de bloqueo manual de cada app (True/False)
        self.apps_status = {app: False for app in APPS_CONFIG.keys()}
        
        # Estado del control por horario
        self.schedule_enabled = False

        self.init_ui()
        
        # Hilo principal de control en segundo plano (Revisa horario y procesos)
        self.stop_thread = False
        self.monitor_thread = threading.Thread(target=self.core_monitor_loop, daemon=True)
        self.monitor_thread.start()

    def init_ui(self):
        # Título
        self.title_label = ctk.CTkLabel(self, text="py.calm", font=ctk.CTkFont(family="Helvetica", size=32, weight="bold"))
        self.title_label.pack(pady=(20, 5))

        self.status_label = ctk.CTkLabel(self, text="Filtro de distracciones independiente", font=ctk.CTkFont(size=13), text_color="#A0A0A0")
        self.status_label.pack(pady=(0, 15))

        # --- SECCIÓN 1: PANEL DE CONTROL DE APPS (ELEGIBLES) ---
        self.apps_frame = ctk.CTkFrame(self, fg_color="#1E293B", corner_radius=10)
        self.apps_frame.pack(fill="both", expand=True, padx=30, pady=10)
        
        self.apps_title = ctk.CTkLabel(self.apps_frame, text="Selecciona qué apps deseas silenciar:", font=ctk.CTkFont(size=13, weight="bold"), text_color="#3B82F6")
        self.apps_title.pack(pady=(10, 10))

        # Contenedor para la cuadrícula de botones/switches de apps
        self.scrollable_apps = ctk.CTkScrollableFrame(self.apps_frame, fg_color="transparent")
        self.scrollable_apps.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.app_switches = {}
        for app_name in APPS_CONFIG.keys():
            # Generamos un contenedor horizontal por cada app
            row_frame = ctk.CTkFrame(self.scrollable_apps, fg_color="transparent")
            row_frame.pack(fill="x", pady=5, padx=10)

            lbl = ctk.CTkLabel(row_frame, text=app_name, font=ctk.CTkFont(size=14, weight="normal"))
            lbl.pack(side="left")

            # Switch independiente para cada app
            switch = ctk.CTkSwitch(
                row_frame, 
                text="Libre", 
                command=lambda name=app_name: self.toggle_app_lock(name)
            )
            switch.pack(side="right")
            self.app_switches[app_name] = switch

        # --- SECCIÓN 2: PROGRAMACIÓN HORARIA GLOBAL ---
        self.time_frame = ctk.CTkFrame(self, fg_color="#1E293B", corner_radius=10)
        self.time_frame.pack(fill="x", padx=30, pady=10)

        self.time_title = ctk.CTkLabel(self.time_frame, text="Automatización por Horario (Formato 24h)", font=ctk.CTkFont(size=12, weight="bold"), text_color="#3B82F6")
        self.time_title.pack(pady=(10, 5))

        self.input_subframe = ctk.CTkFrame(self.time_frame, fg_color="transparent")
        self.input_subframe.pack(pady=5)

        ctk.CTkLabel(self.input_subframe, text="Desde:").grid(row=0, column=0, padx=5)
        self.start_entry = ctk.CTkEntry(self.input_subframe, width=60)
        self.start_entry.insert(0, "09:00")
        self.start_entry.grid(row=0, column=1, padx=5)

        ctk.CTkLabel(self.input_subframe, text="Hasta:").grid(row=0, column=2, padx=5)
        self.end_entry = ctk.CTkEntry(self.input_subframe, width=60)
        self.end_entry.insert(0, "18:00")
        self.end_entry.grid(row=0, column=3, padx=5)

        self.schedule_switch = ctk.CTkSwitch(self.time_frame, text="Forzar silencio de elegidas en este horario", command=self.toggle_schedule)
        self.schedule_switch.pack(pady=(10, 10))

        # Info inferior
        self.info_label = ctk.CTkLabel(self, text="Modo Calma independiente activo mediante psutil.", font=ctk.CTkFont(size=10, slant="italic"), text_color="#606060")
        self.info_label.pack(side="bottom", pady=10)

    def toggle_app_lock(self, app_name):
        """Maneja el encendido y apagado manual de cada interruptor de app."""
        # Si el horario automático está bloqueando, no permitimos cambios manuales
        if self.schedule_enabled:
            return

        current_state = self.app_switches[app_name].get() == 1
        self.apps_status[app_name] = current_state
        
        if current_state:
            self.app_switches[app_name].configure(text="SILENCIADA", progress_color="#EF4444")
        else:
            self.app_switches[app_name].configure(text="Libre", progress_color="#3B82F6")

    def toggle_schedule(self):
        """Activa o desactiva el control estricto por reloj."""
        self.schedule_enabled = self.schedule_switch.get() == 1
        if self.schedule_enabled:
            self.start_entry.configure(state="disabled")
            self.end_entry.configure(state="disabled")
            # Bloqueamos visualmente los interruptores manuales
            for name, sw in self.app_switches.items():
                sw.configure(state="disabled")
        else:
            self.start_entry.configure(state="normal")
            self.end_entry.configure(state="normal")
            for name, sw in self.app_switches.items():
                sw.configure(state="normal")
                # Sincronizar el texto visual con su estado real previo
                if self.apps_status[name]:
                    sw.configure(text="SILENCIADA", progress_color="#EF4444")
                else:
                    sw.configure(text="Libre", progress_color="#3B82F6")

    def core_monitor_loop(self):
        """Bucle inteligente de fondo que intercepta las apps seleccionadas."""
        while not self.stop_thread:
            active_blocking = False
            
            # 1. Comprobar si estamos dentro del horario programado
            if self.schedule_enabled:
                try:
                    now = datetime.datetime.now().time()
                    start_time = datetime.datetime.strptime(self.start_entry.get().strip(), "%H:%M").time()
                    end_time = datetime.datetime.strptime(self.end_entry.get().strip(), "%H:%M").time()

                    if start_time <= end_time:
                        active_blocking = start_time <= now <= end_time
                    else:
                        active_blocking = now >= start_time or now <= end_time
                except ValueError:
                    pass
            
            # 2. Ejecutar la acción de mitigación de notificaciones/procesos
            for app_name, exe_name in APPS_CONFIG.items():
                # Se mitiga si se activó manualmente O si el horario global está activo
                should_kill = self.apps_status[app_name] or (self.schedule_enabled and active_blocking)
                
                if should_kill:
                    # Si el horario está activo, actualizamos la UI de los switches dinámicamente
                    if self.schedule_enabled and active_blocking:
                        self.app_switches[app_name].select()
                        self.app_switches[app_name].configure(text="HORARIO ACTIVO", progress_color="#EF4444")

                    # Buscar el proceso ejecutable en el sistema y cerrarlo para evitar alertas entrantes
                    for proc in psutil.process_iter(['name']):
                        try:
                            if proc.info['name'] and proc.info['name'].lower() == exe_name.lower():
                                proc.terminate()  # Cierra la app de forma segura evitando notificaciones
                        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                            continue
                else:
                    # Si el modo por horario está activo pero estamos fuera de hora, limpia los indicadores
                    if self.schedule_enabled and not active_blocking:
                        self.app_switches[app_name].deselect()
                        self.app_switches[app_name].configure(text="Libre", progress_color="#3B82F6")

            time.sleep(1.5)  # Revisa cada 1.5 segundos para no consumir CPU en exceso

    def on_closing(self):
        self.stop_thread = True
        self.destroy()

if __name__ == "__main__":
    app = PyCalmApp()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    app.mainloop()