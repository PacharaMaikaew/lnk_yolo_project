#src/gui/main_window.py
import os
import sys
import logging
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import datetime
from pathlib import Path

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config_manager import ConfigManager
from src.database_logger import DatabaseLogger
from src.detector import YoloDetectionSystem
from src.gpio_handler import GPIOHandler
from src.gui.camera_frame import CameraFrame
from src.gui.statistics_frame import StatisticsFrame
from src.gui.inspection_history_frame import InspectionHistoryFrame
from src.gui.config_editor import ConfigEditor

class MainWindow(ttk.Frame):
    """
    Main application window with tabs for detection, statistics, history and config.
    """

    def __init__(
        self,
        root: tk.Tk,
        config_manager: ConfigManager,
        db_logger: DatabaseLogger,
        detector: YoloDetectionSystem,
        gpio: GPIOHandler,
    ) -> None:
        super().__init__(root, padding=10)
        self.root = root
        self.logger = logging.getLogger(self.__class__.__name__)
        self.config_manager = config_manager
        self.db_logger = db_logger
        self.detector = detector
        self.gpio = gpio

        self.pack(fill="both", expand=True)
        self._build_menu()
        self._build_tabs()  # This now includes proper attachment
        self._build_status_bar()
        self._initialize_system()
        self._hook_window_close()

    def on_project_change(self, project_name, project_config):
        """Handle project change events from config editor"""
        try:
            # Auto-configure camera frame processing modes
            if hasattr(self, 'camera_frame'):
                self.camera_frame.auto_configure_processing_mode(project_name, project_config)
                self.logger.info(f"Auto-configured processing modes for project: {project_name}")
                
        except Exception as e:
            self.logger.error(f"Error handling project change: {e}")    

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        # File
        file_menu = tk.Menu(menubar, tearoff=False)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Import Configuration", command=self._import_config)
        file_menu.add_command(label="Export Configuration", command=self._export_config)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.on_close)

        # View
        view_menu = tk.Menu(menubar, tearoff=False)
        menubar.add_cascade(label="View", menu=view_menu)
        view_menu.add_command(label="Detection", command=lambda: self.notebook.select(0))
        view_menu.add_command(label="Statistics", command=lambda: self.notebook.select(1))
        view_menu.add_command(label="History", command=lambda: self.notebook.select(2))
        view_menu.add_command(label="Configuration", command=lambda: self.notebook.select(3))

        # Tools
        tools_menu = tk.Menu(menubar, tearoff=False)
        menubar.add_cascade(label="Tools", menu=tools_menu)
        tools_menu.add_command(label="Backup Database", command=self._backup_database)
        tools_menu.add_command(label="Export Statistics", command=self._export_statistics)
        tools_menu.add_command(label="Toggle GPIO Debug", command=self._toggle_gpio_debug)

        # Help
        help_menu = tk.Menu(menubar, tearoff=False)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="About", command=self._show_about)

    def _build_tabs(self) -> None:
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)

        # 1. Create camera frame first
        self.detection_tab = CameraFrame(self.notebook, self.detector)
        self.statistics_tab = StatisticsFrame(self.notebook, self.db_logger)
        self.history_tab = InspectionHistoryFrame(self.notebook, self.db_logger)
        self.config_tab = ConfigEditor(self.notebook, self.config_manager)

        # 2. ✅ ATTACH camera frame to config editor BEFORE adding to notebook
        self.config_tab.attach_camera_frame(self.detection_tab)

        # 3. Add tabs to notebook
        for widget, title in (
            (self.detection_tab, "Detection"),
            (self.statistics_tab, "Statistics"),
            (self.history_tab, "History"),
            (self.config_tab, "Configuration"),
        ):
            self.notebook.add(widget, text=title)

    def _build_status_bar(self) -> None:
        self.status_var = tk.StringVar(value="Ready")
        status = ttk.Label(self, textvariable=self.status_var,
                           relief="sunken", anchor="w")
        status.pack(fill="x", side="bottom", pady=5)

    def _initialize_system(self) -> None:
        """Wire up detection, image capture and GPIO monitoring."""
        # Image capture directory
        captures = Path(__file__).parent / "captures"
        captures.mkdir(exist_ok=True)

        self.detector.enable_image_capture(str(captures))
        self.camera_frame = self.detection_tab  # alias
        self.camera_frame.start()

        self.gpio.callback = self._on_gpio_trigger
        self.gpio.initialize()
        self.gpio.start_monitoring()

    def _hook_window_close(self) -> None:
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ───────────────── GPIO INSPECTION ─────────────────

    def _on_gpio_trigger(self) -> None:
        """Non-blocking GPIO trigger handler."""
        self.logger.debug("GPIO trigger received")
        self.notebook.select(0)
        self.status_var.set("Starting inspection...")
        self.gpio.set_status('busy', True)

        def worker():
            try:
                # LDL process barcode first
                results = self.detector.process_frame_barcode_first(
                    input_frame=None,
                        barcode_timeout=10,
                        progress_callback=None
                    )
                # AXC
                # self.camera_frame.run_inference()
                success = results.pop('is_valid', False)
                # self.after(0, lambda: self._complete_inspection(success, results))
            except Exception as err:
                self.after(0, lambda: self._handle_inspection_error(err))

        threading.Thread(target=worker, daemon=True).start()

    def _complete_inspection(self, success: bool, results: dict) -> None:
        """UI update after GPIO-triggered inspection."""
        try:
            if success:
                self.gpio.signal_pass(1.0)
                self.status_var.set(f"PASS – #{results.get('barcode', 'N/A')}")
            else:
                self.gpio.signal_fail(1.0)
                self.status_var.set(f"FAIL – #{results.get('barcode', 'N/A')}")
            self.camera_frame.latest_detection_results = results
        finally:
            self.gpio.set_status('busy', False)

    def _handle_inspection_error(self, error: Exception) -> None:
        self.logger.error("Inspection error", exc_info=error)
        self.gpio.signal_fail(1.0)
        self.status_var.set(f"ERROR: {error}")
        self.db_logger.log_system_event("GPIO_INSPECTION_ERROR", str(error))
        self.gpio.set_status('busy', False)

    # ───────────────── MENU ACTIONS ─────────────────

    def _import_config(self) -> None:
        path = filedialog.askopenfilename(
            title="Import Configuration",
            filetypes=[("JSON", "*.json"), ("All", "*.*")]
        )
        if not path:
            return
        if self.config_manager.import_config(path):
            messagebox.showinfo("Imported", "Configuration loaded")
            self._restart_detection()
        else:
            messagebox.showerror("Error", "Failed to import config")

    def _export_config(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Export Configuration",
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All", "*.*")]
        )
        if path and self.config_manager.export_config(path):
            messagebox.showinfo("Exported", "Configuration saved")
        else:
            messagebox.showerror("Error", "Export failed")

    def _backup_database(self) -> None:
        try:
            self.db_logger._backup_database()
            messagebox.showinfo("Success", "Database backup complete")
        except Exception as err:
            self.logger.exception("Database backup failed")
            messagebox.showerror("Error", f"Backup failed: {err}")

    def _export_statistics(self) -> None:
        self.notebook.select(1)
        self.statistics_tab.export_data()

    def _toggle_gpio_debug(self) -> None:
        self.gpio.debug_mode = not self.gpio.debug_mode
        state = "on" if self.gpio.debug_mode else "off"
        self.status_var.set(f"GPIO debug {state}")
        messagebox.showinfo("GPIO Debug", f"Debug mode is {state}")

    def _show_about(self) -> None:
        about = (
            "Automation Inspection System\n"
            "Version 2.0.0 – Barcode-First Edition\n\n"
            "© 2025 All rights reserved"
        )
        messagebox.showinfo("About", about)

    def _restart_detection(self) -> None:
        """Tear down and rebuild the detector with new config."""
        self.camera_frame.stop()
        self.detector.cleanup()

        self.detector = YoloDetectionSystem(self.config_manager, self.db_logger)
        self.camera_frame.detector = self.detector
        self.camera_frame.start()
        self.status_var.set("Detection system restarted")

    def run(self) -> None:
        """Launch the GUI event loop."""
        self.logger.info("GUI entering mainloop")
        self.root.mainloop()

    def on_close(self) -> None:
        """Clean shutdown of all subsystems."""
        self.logger.info("Application shutdown initiated by user")
        try:
            self.camera_frame.stop()
            self.detector.cleanup()
            self.gpio.cleanup()
            self.history_tab.on_close()
            self.db_logger.log_system_event("SHUTDOWN", "User closed GUI")
        except Exception:
            self.logger.exception("Error during shutdown")
        finally:
            self.root.destroy()
