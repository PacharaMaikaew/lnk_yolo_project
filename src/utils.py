#src/utils.py
import os
import platform
import subprocess
from tkinter import messagebox

def open_file(file_path):
    """
    Open a file with the system's default application (cross-platform)
    
    Args:
        file_path: Path to the file to open
        
    Returns:
        Boolean indicating success
    """
    try:
        if platform.system() == 'Windows':
            os.startfile(file_path)
        elif platform.system() == 'Darwin':  # macOS
            subprocess.run(['open', file_path])
        else:  # Linux and other Unix-like systems
            subprocess.run(['xdg-open', file_path])
        return True
    except Exception as e:
        messagebox.showerror("Error", f"Could not open file: {e}")
        return False

def ensure_dir(directory):
    """
    Ensure a directory exists, creating it if necessary
    
    Args:
        directory: Directory path to ensure exists
        
    Returns:
        Path to the directory
    """
    os.makedirs(directory, exist_ok=True)
    return directory

def get_timestamp_str(format="%Y%m%d_%H%M%S"):
    """
    Get current timestamp as a string
    
    Args:
        format: Time format string
        
    Returns:
        Formatted timestamp string
    """
    import datetime
    return datetime.datetime.now().strftime(format)

def format_iso_datetime(iso_str, format="%Y-%m-%d %H:%M:%S"):
    """
    Format ISO datetime string to a human-readable format
    
    Args:
        iso_str: ISO format datetime string
        format: Output format
        
    Returns:
        Formatted datetime string
    """
    try:
        import datetime
        dt = datetime.datetime.fromisoformat(iso_str)
        return dt.strftime(format)
    except:
        return iso_str  # Return original if parsing fails