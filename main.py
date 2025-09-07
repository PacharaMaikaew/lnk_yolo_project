#!/usr/bin/env python3
# main.py

import sys
import argparse
import logging
import logging.config
import time
import tkinter as tk
from tkinter import ttk
from pathlib import Path

from src.config_manager      import ConfigManager
from src.database_logger     import DatabaseLogger
from src.detector            import YoloDetectionSystem
from src.gui.main_window     import MainWindow
from src.gpio_handler        import GPIOHandler

def setup_logging(log_dir: Path):
    log_dir.mkdir(exist_ok=True)
    logfile = log_dir / f"{time.strftime('%Y%m%d_%H%M%S')}.log"
    config = {
      "version": 1,
      "formatters": {
        "default": {
          "format": "%(asctime)s %(name)-20s %(levelname)-8s %(message)s"
        }
      },
      "handlers": {
        "console": {
          "class": "logging.StreamHandler",
          "formatter": "default",
          "level": "INFO",
        },
        "file": {
          "class": "logging.FileHandler",
          "formatter": "default",
          "filename": str(logfile),
          "level": "INFO",
        },
      },
      "root": {
        "handlers": ["console", "file"],
        "level": "INFO",
      },
    }
    logging.config.dictConfig(config)
    return logging.getLogger(__name__)

def setup_theme(root, theme_name):
    """Set up application theme"""
    try:
        # Set up ttk style
        style = ttk.Style(root)
        
        if theme_name == 'system':
            # Try to use system theme
            try:
                import darkdetect
                theme_name = 'dark' if darkdetect.isDark() else 'light'
            except ImportError:
                theme_name = 'light'  # Default to light if darkdetect not available
        
        if theme_name == 'dark':
            # Try to use a dark theme if available
            try:
                root.tk.call("source", "src/gui/themes/azure-dark.tcl")
                style.theme_use("azure-dark")
            except tk.TclError:
                try:
                    # Fall back to built-in dark theme if Azure not available
                    style.theme_use("equilux")
                except tk.TclError:
                    print("Dark theme not available, using default theme")
        else:
            # Light theme (default)
            try:
                root.tk.call("source", "src/gui/themes/azure.tcl")
                style.theme_use("azure")
            except tk.TclError:
                # Use standard theme
                style.theme_use("clam")
        
        # Configure colors for better contrast
        if theme_name == 'dark':
            root.configure(background='#333333')
            style.configure("TFrame", background='#333333')
            style.configure("TLabel", background='#333333', foreground='white')
            style.configure("TButton", background='#555555', foreground='white')
        else:
            root.configure(background='#f0f0f0')
            style.configure("TFrame", background='#f0f0f0')
            style.configure("TLabel", background='#f0f0f0', foreground='black')
            style.configure("TButton", background='#e0e0e0', foreground='black')
        
    except Exception as e:
        print(f"Error setting up theme: {e}")

def make_parser():
    parser = argparse.ArgumentParser(prog="yolo-inspect",
        description="YOLO-based inspection system")
    sub = parser.add_subparsers(dest="mode", required=True)

    cli = sub.add_parser("cli", help="Run in command-line mode")
    cli.add_argument("-c","--config", default="config/config.json")
    cli.add_argument("--capture", action="store_true")
    cli.add_argument("--capture-dir", default="captures")
    cli.add_argument("--debug", action="store_true")

    gui = sub.add_parser("gui", help="Run with a Tkinter GUI")
    gui.add_argument("-c","--config", default="config/config.json")
    gui.add_argument("--theme", choices=["light","dark","system"], default="system")

    return parser

def run_cli(args):
    logger = logging.getLogger("yolo-inspect.cli")
    cfg   = ConfigManager(args.config)
    db    = DatabaseLogger(cfg)
    sys   = YoloDetectionSystem(cfg, db)

    logger.info("Starting in CLI mode")
    db.log_system_event("STARTUP","CLI")
    if args.capture:
        sys.enable_image_capture(args.capture_dir)
    if args.debug:
        sys.enable_debug_mode()

    try:
        sys.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    except Exception as e:
        logger.exception("Fatal error")
        db.log_system_event("ERROR", str(e))
    finally:
        sys.cleanup()
        db.log_system_event("SHUTDOWN","CLI")
        logger.info("Shutdown complete")

def run_gui(args):
    logger = logging.getLogger("yolo-inspect.gui")
    logger.info("Starting in GUI mode")

    # 1. Load configuration
    cfg = ConfigManager(args.config)

    # 2. Set up logging/database
    db_logger = DatabaseLogger(cfg)

    # 3. Initialize YOLO detection system
    detector = YoloDetectionSystem(cfg, db_logger)

    # 4. Initialize GPIO handler using cfg (not self)
    gpio = GPIOHandler(
        callback=None,
        debug=cfg.config.get("gpio_debug", False)
    )

    root = tk.Tk()
    root.title("AXC Inspection")
    root.geometry("1280x800")
    # from src.gui.theme import apply_theme
    setup_theme(root, args.theme)

    try:
        MainWindow(root, cfg, db_logger, detector, gpio).run()   # assume you add a `.run()` wrapper
    except Exception:
        logger.exception("GUI crashed")
        tk.messagebox.showerror("Error", "Unexpected error. See log for details.")
    finally:
        logger.info("GUI exiting")

def main(argv=None):
    args   = make_parser().parse_args(argv)
    logger = setup_logging(Path("logs"))
    if args.mode == "cli":
        run_cli(args)
    else:
        run_gui(args)

if __name__=="__main__":
    main()
