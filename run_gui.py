#!/usr/bin/env python3
# run_gui.py
"""
GUI application launcher for YOLO-based inspection system
"""

import os
import sys
import argparse
import tkinter as tk
from tkinter import ttk

# Add the src directory to the path for imports
src_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), 'src'))
if src_dir not in sys.path:
    sys.path.append(src_dir)

from src.config_manager import ConfigManager
from src.gui.main_window import MainWindow

def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(description='Automation Inspection System')
    
    parser.add_argument('-c', '--config', type=str, default='config/config.json',
                       help='Path to configuration file')
    parser.add_argument('--theme', type=str, choices=['light', 'dark', 'system'],
                       default='system', help='UI theme')
    
    return parser.parse_args()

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

def main():
    """Main entry point"""
    # Parse command line arguments
    args = parse_arguments()
    
    # Create main window
    root = tk.Tk()
    root.title("Automation Inspection System")
    root.geometry("1280x800")
    
    # Set up theme
    setup_theme(root, args.theme)
    
    # Load configuration
    config_manager = ConfigManager(args.config)
    
    try:
        # Create main application window
        app = MainWindow(root, config_manager)
        
        # Run the application
        root.mainloop()
    except Exception as e:
        import traceback
        traceback.print_exc()
        tk.messagebox.showerror("Error", f"Application error: {e}")

if __name__ == "__main__":
    main()