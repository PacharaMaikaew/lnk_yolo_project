#src/gui/inspection_history_frame.py
import os
import tkinter as tk
from tkinter import ttk, messagebox
import cv2
import datetime
import threading
import queue
import logging
from PIL import Image, ImageTk

# Import utils
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import open_file, format_iso_datetime

class_to_pn = {
    "rubber": "GASKET SPEAKER WALL D6310 E1 (AXC3112642LF)",
    "triangle": "SPEAKER (AXC3137396LF)",
    "curved": "LIGHT GUIDE TOP CHASSIS (AXC3174297LF)",
    "screw": "SCREW TX6 DOME M2x5 8.8 (AXC1026550LF)",
    "black dome": "LENS FRESNEL NCL-10R (AXC2312547LF)",
    "black rectangle": "GASKET MIC BACK D6310 E1 (AXC3113307LF)",
    "speaker": "SENSOR SEN66-SIN-T (AXC3015391LF)"
}

class InspectionHistoryFrame(ttk.Frame):
    """Frame for displaying inspection history with images"""
    
    def __init__(self, parent, db_logger):
        super().__init__(parent, padding=10)
        self.parent = parent
        self.logger = logging.getLogger(self.__class__.__name__)
        self.db_logger = db_logger
        
        # Initialize UI components
        self.create_widgets()
        
        # Image loading queue and thread
        self.image_queue = queue.Queue()
        self.image_thread = None
        self.stop_event = threading.Event()
        
        # Start image loading thread
        self.start_image_thread()
    
    def create_widgets(self):
        """Create UI components"""
        # Control panel
        control_frame = ttk.Frame(self)
        control_frame.pack(fill="x", pady=5)
        
        # Filter options
        ttk.Label(control_frame, text="Filter:").pack(side="left", padx=5)
        
        # Date range
        self.date_var = tk.StringVar(value="Last 7 Days")
        date_combo = ttk.Combobox(control_frame, textvariable=self.date_var, 
                                 values=["Today", "Last 7 Days", "Last 30 Days", "All"])
        date_combo.pack(side="left", padx=5)
        
        # Project filter
        ttk.Label(control_frame, text="Project:").pack(side="left", padx=5)
        self.project_var = tk.StringVar(value="All Projects")
        self.project_combo = ttk.Combobox(control_frame, textvariable=self.project_var, width=20)
        self.project_combo.pack(side="left", padx=5)
        
        # Status filter
        ttk.Label(control_frame, text="Status:").pack(side="left", padx=5)
        self.status_var = tk.StringVar(value="All")
        status_combo = ttk.Combobox(control_frame, textvariable=self.status_var, 
                                   values=["All", "Pass", "Fail"])
        status_combo.pack(side="left", padx=5)
        
        # Refresh button
        refresh_btn = ttk.Button(control_frame, text="Refresh", command=self.refresh_history)
        refresh_btn.pack(side="right", padx=5)
        
        # Create split pane
        paned_window = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        paned_window.pack(fill="both", expand=True, pady=10)
        
        # List frame (left side)
        list_frame = ttk.Frame(paned_window, padding=5)
        
        # Detail frame (right side)
        detail_frame = ttk.Frame(paned_window, padding=5)
        
        paned_window.add(list_frame, weight=1)
        paned_window.add(detail_frame, weight=2)
        
        # Create history list view
        columns = ("id", "datetime", "barcode", "project", "status")
        self.history_tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="browse")
        
        # Configure columns
        self.history_tree.heading("id", text="ID")
        self.history_tree.heading("datetime", text="Date/Time")
        self.history_tree.heading("barcode", text="Barcode")
        self.history_tree.heading("project", text="Project")
        self.history_tree.heading("status", text="Status")
        
        self.history_tree.column("id", width=50)
        self.history_tree.column("datetime", width=150)
        self.history_tree.column("barcode", width=120)
        self.history_tree.column("project", width=150)
        self.history_tree.column("status", width=80)
        
        # Add scrollbar
        list_scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.history_tree.yview)
        self.history_tree.configure(yscrollcommand=list_scrollbar.set)
        
        # Pack list components
        self.history_tree.pack(side="left", fill="both", expand=True)
        list_scrollbar.pack(side="right", fill="y")
        
        # Create detail view
        # Image view
        image_frame = ttk.LabelFrame(detail_frame, text="Inspection Image")
        image_frame.pack(fill="both", expand=True, pady=5)
        
        self.image_canvas = tk.Canvas(image_frame, bg="black")
        self.image_canvas.pack(fill="both", expand=True, padx=5, pady=5)
        
        # Details
        details_frame = ttk.LabelFrame(detail_frame, text="Inspection Details")
        details_frame.pack(fill="x", pady=5)
        
        # Create scrollable text area for details
        detail_scroll = ttk.Scrollbar(details_frame)
        detail_scroll.pack(side="right", fill="y")
        
        self.detail_text = tk.Text(details_frame, height=10, wrap="word", 
                                 yscrollcommand=detail_scroll.set)
        self.detail_text.pack(fill="both", expand=True, padx=5, pady=5)
        detail_scroll.config(command=self.detail_text.yview)
        
        # Bind selection event
        self.history_tree.bind("<<TreeviewSelect>>", self.on_inspection_selected)
        
        # Initialize project list
        self.update_project_list()
        
        # Load initial data
        self.refresh_history()
    
    def update_project_list(self):
        """Update the project filter dropdown with available projects"""
        try:
            conn = self.db_logger._get_connection()
            cursor = conn.cursor()
            
            cursor.execute('''
            SELECT DISTINCT project FROM inspections
            WHERE project IS NOT NULL
            ORDER BY project
            ''')
            
            projects = [row[0] for row in cursor.fetchall()]
            conn.close()
            
            # Update combobox values
            self.project_combo['values'] = ["All Projects"] + projects
            
        except Exception as e:
            self.logger.error(f"Error updating project list: {e}")
    
    def refresh_history(self):
        """Refresh the history list based on filters"""
        try:
            # Clear existing items
            for item in self.history_tree.get_children():
                self.history_tree.delete(item)
            
            # Get filter values
            date_filter = self.date_var.get()
            project_filter = self.project_var.get()
            status_filter = self.status_var.get()
            
            # Calculate date range
            end_date = datetime.date.today()
            
            if date_filter == "Today":
                start_date = end_date
            elif date_filter == "Last 7 Days":
                start_date = end_date - datetime.timedelta(days=7)
            elif date_filter == "Last 30 Days":
                start_date = end_date - datetime.timedelta(days=30)
            else:  # All
                start_date = datetime.date(2000, 1, 1)
            
            # Build SQL query conditions
            conditions = ["date(timestamp) BETWEEN ? AND ?"]
            params = [start_date.isoformat(), end_date.isoformat()]
            
            if project_filter != "All Projects":
                conditions.append("project = ?")
                params.append(project_filter)
            
            if status_filter != "All":
                if status_filter == "Pass":
                    conditions.append("valid = 1")
                else:
                    conditions.append("valid = 0")
            
            # Get inspections
            conn = self.db_logger._get_connection()
            cursor = conn.cursor()
            
            query = f'''
            SELECT id, timestamp, barcode, project, valid, image_path
            FROM inspections
            WHERE {" AND ".join(conditions)}
            ORDER BY timestamp DESC
            LIMIT 200
            '''
            
            cursor.execute(query, params)
            
            inspections = cursor.fetchall()
            conn.close()
            
            # Add to treeview
            for insp in inspections:
                insp_id, timestamp, barcode, project, valid, image_path = insp
                
                # Format timestamp
                try:
                    formatted_time = datetime.datetime.fromisoformat(timestamp).strftime('%Y-%m-%d %H:%M:%S')
                except:
                    formatted_time = timestamp
                
                # Format status
                status = "Pass" if valid else "Fail"
                
                # Add to tree with appropriate tag for coloring
                item_id = self.history_tree.insert("", "end", values=(
                    insp_id,
                    formatted_time,
                    barcode or "N/A",
                    project or "Unknown",
                    status
                ))
                
                # Apply color tag
                self.history_tree.item(item_id, tags=(status.lower(),))
            
            # Configure tags
            self.history_tree.tag_configure("pass", background="#e6ffe6")  # Light green
            self.history_tree.tag_configure("fail", background="#ffe6e6")  # Light red
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to refresh history: {e}")
    
    def on_inspection_selected(self, event):
        """Handle selection of an inspection in the list"""
        try:
            selection = self.history_tree.selection()
            if not selection:
                return
                
            # Get selected inspection ID
            selected_item = self.history_tree.item(selection[0])
            inspection_id = selected_item['values'][0]
            
            # Queue the image loading to avoid UI freezes
            self.image_queue.put(inspection_id)
            
            # Clear current display while loading
            self.detail_text.delete(1.0, tk.END)
            self.detail_text.insert(tk.END, "Loading inspection details...")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to select inspection: {e}")
    
    def start_image_thread(self):
        """Start the background thread for loading images"""
        if self.image_thread is None:
            self.stop_event.clear()
            self.image_thread = threading.Thread(target=self.process_image_queue)
            self.image_thread.daemon = True
            self.image_thread.start()
    
    def stop_image_thread(self):
        """Stop the background thread"""
        if self.image_thread is not None:
            self.stop_event.set()
            self.image_thread.join()
            self.image_thread = None
    
    def process_image_queue(self):
        """Background thread to process image loading queue"""
        while not self.stop_event.is_set():
            try:
                # Wait for an item with a timeout to allow checking stop_event
                try:
                    inspection_id = self.image_queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                
                # Load inspection details
                inspection = self.db_logger.get_inspection_details(inspection_id)
                
                # Use after() to update UI in the main thread
                self.after(10, lambda i=inspection: self.display_inspection_details(i))
                
                self.image_queue.task_done()
                
            except Exception as e:
                self.logger.error(f"Error in image processing thread: {e}")
                # Sleep briefly before continuing
                import time
                time.sleep(0.1)
    
    def display_inspection_details(self, inspection):
        """Display inspection details in the UI"""
        try:
            if not inspection:
                return
                
            # Update details text
            self.detail_text.delete(1.0, tk.END)
            
            # Format timestamp
            try:
                timestamp = datetime.datetime.fromisoformat(inspection['timestamp']).strftime('%Y-%m-%d %H:%M:%S')
            except:
                timestamp = inspection['timestamp']
                
            # Basic info
            self.detail_text.insert(tk.END, f"Timestamp: {timestamp}\n")
            self.detail_text.insert(tk.END, f"Barcode: {inspection['barcode'] or 'Not detected'}\n")
            self.detail_text.insert(tk.END, f"Project: {inspection['project'] or 'Unknown'}\n")
            
            # Status with color
            status_text = "PASS" if inspection['valid'] else "FAIL"
            self.detail_text.insert(tk.END, f"Status: {status_text}\n", "status")
            self.detail_text.tag_configure("status", 
                                         foreground="green" if inspection['valid'] else "red", 
                                         font=('', 10, 'bold'))
            
            # Component details
            self.detail_text.insert(tk.END, "\nComponent Counts:\n", "heading")
            self.detail_text.tag_configure("heading", font=('', 10, 'bold'))
            
            required_counts = {
                "rubber": 1,
                "triangle": 1,
                "curved": 4,
                "screw": 4,
                "black dome": 1,
                "black rectangle": 1,
                "speaker": 1
            }
            self.logger.info(inspection)
            quit()
            if 'component_counts' in inspection:
                for component, counts in inspection['component_counts'].items():
                    expected = counts['expected']
                    actual = counts['actual']
                    is_ok = actual >= expected
                    
                    self.detail_text.insert(tk.END, f"  {class_to_pn[component].upper()}: ")
                    self.detail_text.insert(tk.END, f"{actual}/{expected}\n", 
                                         "pass" if is_ok else "fail")
            
            # Color validation
            if inspection['color_name']:
                self.detail_text.insert(tk.END, "\nColor Information:\n", "heading")
                self.detail_text.insert(tk.END, f"  Detected: {inspection['color_name']}\n")
                
                if 'color_valid' in inspection:
                    is_valid = inspection['color_valid']
                    self.detail_text.insert(tk.END, f"  Status: ")
                    self.detail_text.insert(tk.END, "OK\n" if is_valid else "NG\n", 
                                         "pass" if is_valid else "fail")
            
            # HSV values
            if 'color_data' in inspection and inspection['color_data']:
                self.detail_text.insert(tk.END, "\nHSV Values:\n", "heading")
                for component, data in inspection['color_data'].items():
                    hsv = data['hsv']
                    self.detail_text.insert(tk.END, f"  {component.capitalize()}: ")
                    self.detail_text.insert(tk.END, f"H:{hsv[0]}, S:{hsv[1]}, V:{hsv[2]}\n")
            
            # Configure text tags
            self.detail_text.tag_configure("pass", foreground="green")
            self.detail_text.tag_configure("fail", foreground="red")
            
            # Display image if available
            self.display_inspection_image(inspection)
            
        except Exception as e:
            self.logger.error(f"Error displaying inspection details: {e}")
            self.detail_text.delete(1.0, tk.END)
            self.detail_text.insert(tk.END, f"Error displaying inspection details: {e}")
    
    def display_inspection_image(self, inspection):
        """Display the inspection image with original annotations"""
        try:
            # Clear current image
            self.image_canvas.delete("all")
            
            # Check if we have an image path
            image_path = inspection.get('image_path')
            if not image_path or not os.path.exists(image_path):
                self.image_canvas.create_text(
                    self.image_canvas.winfo_width() // 2,
                    self.image_canvas.winfo_height() // 2,
                    text="No image available", fill="white", font=('', 12))
                return
            
            # Load image
            img = cv2.imread(image_path)
            if img is None:
                self.image_canvas.create_text(
                    self.image_canvas.winfo_width() // 2,
                    self.image_canvas.winfo_height() // 2,
                    text="Failed to load image", fill="white", font=('', 12))
                return
            
            # The image already has the annotations baked in from when it was saved
            # Convert to RGB for PIL
            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            
            # Resize to fit canvas
            canvas_width = self.image_canvas.winfo_width()
            canvas_height = self.image_canvas.winfo_height()
            
            if canvas_width > 1 and canvas_height > 1:
                # Aspect ratio preserving resize
                h, w = img_rgb.shape[:2]
                ratio = min(canvas_width / w, canvas_height / h)
                new_size = (int(w * ratio), int(h * ratio))
                
                img_resized = cv2.resize(img_rgb, new_size)
                
                # Convert to PhotoImage
                pil_img = Image.fromarray(img_resized)
                self.photo = ImageTk.PhotoImage(image=pil_img)
                
                # Display on canvas
                self.image_canvas.create_image(
                    canvas_width // 2, canvas_height // 2,
                    image=self.photo, anchor=tk.CENTER)
            
        except Exception as e:
            self.image_canvas.delete("all")
            self.image_canvas.create_text(
                self.image_canvas.winfo_width() // 2,
                self.image_canvas.winfo_height() // 2,
                text=f"Error: {e}", fill="red", font=('', 10))
            self.logger.error(f"Error displaying image: {e}")
    
    def on_close(self):
        """Clean up resources when closing"""
        self.stop_image_thread()


if __name__ == "__main__":
    # For testing the module directly
    import sys
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from config_manager import ConfigManager
    from database_logger import DatabaseLogger
    
    root = tk.Tk()
    root.title("Inspection History")
    root.geometry("1200x800")
    
    config_manager = ConfigManager()
    db_logger = DatabaseLogger(config_manager)
    
    history_frame = InspectionHistoryFrame(root, db_logger)
    history_frame.pack(fill="both", expand=True)
    
    root.protocol("WM_DELETE_WINDOW", lambda: (history_frame.on_close(), root.destroy()))
    
    root.mainloop()