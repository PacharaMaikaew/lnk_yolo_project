#src/gui/statistics_frame.py
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import datetime
import logging
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import open_file, format_iso_datetime

class StatisticsFrame(ttk.Frame):
    """Frame for displaying inspection statistics"""
    
    def __init__(self, parent, db_logger):
        super().__init__(parent, padding=10)
        self.parent = parent
        self.logger = logging.getLogger(self.__class__.__name__)
        self.db_logger = db_logger
        
        # Create widgets
        self.create_widgets()
    
    def create_widgets(self):
        """Create statistics widgets"""
        # Controls
        control_frame = ttk.Frame(self)
        control_frame.pack(fill="x", pady=5)
        
        ttk.Label(control_frame, text="View Statistics For:").pack(side="left", padx=5)
        
        # Project selection
        self.project_var = tk.StringVar(value="All Projects")
        self.project_combo = ttk.Combobox(control_frame, textvariable=self.project_var, width=30)
        self.project_combo.pack(side="left", padx=5)
        
        # Time period
        ttk.Label(control_frame, text="Period:").pack(side="left", padx=5)
        self.period_var = tk.StringVar(value="Today")
        period_combo = ttk.Combobox(control_frame, textvariable=self.period_var, 
                                    values=["Today", "Yesterday", "Last 7 Days", "Last 30 Days", "All Time"])
        period_combo.pack(side="left", padx=5)
        
        # Refresh button
        ttk.Button(control_frame, text="Refresh", command=self.refresh_statistics).pack(side="right", padx=5)
        
        # Export button
        ttk.Button(control_frame, text="Export Data", command=self.export_data).pack(side="right", padx=5)
        
        # Statistics notebook
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, pady=10)
        
        # Summary tab
        self.summary_frame = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.summary_frame, text="Summary")
        
        # Details tab
        self.details_frame = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.details_frame, text="Details")
        
        # Recent inspections tab
        self.recent_frame = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.recent_frame, text="Recent Inspections")
        
        # Populate project combo
        self.update_project_list()
        
        # Initial refresh
        self.refresh_statistics()
    
    def update_project_list(self):
        """Update project list in combo box"""
        try:
            # Get distinct projects from database
            conn = self.db_logger._get_connection()
            cursor = conn.cursor()
            
            cursor.execute('''
            SELECT DISTINCT project FROM inspections
            WHERE project IS NOT NULL
            ORDER BY project
            ''')
            
            projects = [row[0] for row in cursor.fetchall()]
            conn.close()
            
            # Update combobox
            self.project_combo['values'] = ["All Projects"] + projects
            
        except Exception as e:
            print(f"Error updating project list: {e}")
    
    def refresh_statistics(self):
        """Refresh statistics display"""
        try:
            # Clear existing frames
            for widget in self.summary_frame.winfo_children():
                widget.destroy()
                
            for widget in self.details_frame.winfo_children():
                widget.destroy()
                
            for widget in self.recent_frame.winfo_children():
                widget.destroy()
            
            # Get date range based on period
            period = self.period_var.get()
            end_date = datetime.date.today()
            
            if period == "Today":
                start_date = end_date
            elif period == "Yesterday":
                start_date = end_date - datetime.timedelta(days=1)
                end_date = start_date
            elif period == "Last 7 Days":
                start_date = end_date - datetime.timedelta(days=6)
            elif period == "Last 30 Days":
                start_date = end_date - datetime.timedelta(days=29)
            else:  # All Time
                start_date = datetime.date(2000, 1, 1)  # Far in the past
            
            # Get statistics
            project = None if self.project_var.get() == "All Projects" else self.project_var.get()
            
            # Update summary tab
            self.update_summary_tab(start_date, end_date, project)
            
            # Update details tab
            self.update_details_tab(start_date, end_date, project)
            
            # Update recent inspections tab
            self.update_recent_tab(project)
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to refresh statistics: {e}")
    
    def update_summary_tab(self, start_date, end_date, project):
        """Update summary statistics tab"""
        try:
            # Get statistics from database
            conn = self.db_logger._get_connection()
            cursor = conn.cursor()
            
            # Build query conditions
            conditions = ["date(timestamp) BETWEEN ? AND ?"]
            params = [start_date.isoformat(), end_date.isoformat()]
            
            if project:
                conditions.append("project = ?")
                params.append(project)
            
            where_clause = " AND ".join(conditions)
            
            # Total inspections and pass rate
            cursor.execute(f'''
            SELECT COUNT(*) as total, SUM(valid) as valid, 
                   SUM(CASE WHEN color_valid = 0 THEN 1 ELSE 0 END) as color_fails
            FROM inspections
            WHERE {where_clause}
            ''', params)
            
            row = cursor.fetchone()
            total_inspections = row[0] or 0
            valid_inspections = row[1] or 0
            color_fails = row[2] or 0
            
            # Component failures
            cursor.execute(f'''
            SELECT component_type, SUM(expected_count - actual_count) as missing_count
            FROM component_counts
            JOIN inspections ON component_counts.inspection_id = inspections.id
            WHERE {where_clause} AND actual_count < expected_count
            GROUP BY component_type
            ORDER BY missing_count DESC
            ''', params)
            
            component_failures = cursor.fetchall()
            
            # Most common missing components
            cursor.execute(f'''
            SELECT component_type, COUNT(*) as fail_count
            FROM component_counts
            JOIN inspections ON component_counts.inspection_id = inspections.id
            WHERE {where_clause} AND actual_count < expected_count
            GROUP BY component_type
            ORDER BY fail_count DESC
            LIMIT 3
            ''', params)
            
            top_failures = cursor.fetchall()
            
            conn.close()
            
            # Create summary widgets
            summary_header = ttk.Label(self.summary_frame, 
                                     text=f"Summary Statistics: {self.period_var.get()}", 
                                     font=('', 12, 'bold'))
            summary_header.pack(fill="x", pady=10)
            
            # Total inspections and pass rate
            stats_frame = ttk.Frame(self.summary_frame)
            stats_frame.pack(fill="x", pady=5)
            
            ttk.Label(stats_frame, text=f"Total Inspections: {total_inspections}").grid(row=0, column=0, sticky="w", padx=10)
            
            pass_rate = (valid_inspections / total_inspections * 100) if total_inspections > 0 else 0
            ttk.Label(stats_frame, text=f"Pass Rate: {pass_rate:.1f}%").grid(row=0, column=1, sticky="w", padx=10)
            
            component_fail_rate = (sum(row[1] for row in component_failures) / total_inspections) if total_inspections > 0 else 0
            ttk.Label(stats_frame, text=f"Avg. Missing Components: {component_fail_rate:.2f}").grid(row=1, column=0, sticky="w", padx=10)
            
            color_fail_rate = (color_fails / total_inspections * 100) if total_inspections > 0 else 0
            ttk.Label(stats_frame, text=f"Color Failure Rate: {color_fail_rate:.1f}%").grid(row=1, column=1, sticky="w", padx=10)
            
            # Top failures
            if top_failures:
                failures_frame = ttk.LabelFrame(self.summary_frame, text="Most Common Failures")
                failures_frame.pack(fill="x", pady=10, padx=5)
                
                for i, (component, count) in enumerate(top_failures):
                    ttk.Label(failures_frame, text=f"{component.capitalize()}: {count} failures").pack(anchor="w", padx=10, pady=2)
            
            # If no data
            if total_inspections == 0:
                ttk.Label(self.summary_frame, text="No inspection data for the selected period.", 
                         font=('', 11, 'italic')).pack(pady=20)
            
        except Exception as e:
            print(f"Error updating summary tab: {e}")
            ttk.Label(self.summary_frame, text=f"Error loading statistics: {e}", 
                     foreground="red").pack(pady=20)
    
    def update_details_tab(self, start_date, end_date, project):
        """Update detailed statistics tab"""
        try:
            # Create a treeview for detailed statistics
            columns = ("date", "project", "inspections", "pass_rate", "most_common_failure")
            treeview = ttk.Treeview(self.details_frame, columns=columns, show="headings")
            
            # Configure columns
            treeview.heading("date", text="Date")
            treeview.heading("project", text="Project")
            treeview.heading("inspections", text="Inspections")
            treeview.heading("pass_rate", text="Pass Rate")
            treeview.heading("most_common_failure", text="Most Common Failure")
            
            treeview.column("date", width=100)
            treeview.column("project", width=200)
            treeview.column("inspections", width=100)
            treeview.column("pass_rate", width=100)
            treeview.column("most_common_failure", width=200)
            
            # Add scrollbar
            scrollbar = ttk.Scrollbar(self.details_frame, orient="vertical", command=treeview.yview)
            treeview.configure(yscrollcommand=scrollbar.set)
            
            # Pack widgets
            scrollbar.pack(side="right", fill="y")
            treeview.pack(fill="both", expand=True)
            
            # Get statistics from database
            statistics = self.db_logger.get_daily_statistics(start_date.isoformat(), end_date.isoformat())
            
            # Filter by project if needed
            if project:
                statistics = [stat for stat in statistics if stat['project'] == project]
            
            # Add data to treeview
            for stat in statistics:
                pass_rate = f"{stat['pass_rate']:.1f}%"
                treeview.insert("", "end", values=(
                    stat['date'],
                    stat['project'],
                    stat['inspections_total'],
                    pass_rate,
                    stat['most_common_failure']
                ))
            
            # If no data
            if not statistics:
                ttk.Label(self.details_frame, text="No inspection data for the selected period.", 
                         font=('', 11, 'italic')).pack(pady=20)
            
        except Exception as e:
            print(f"Error updating details tab: {e}")
            ttk.Label(self.details_frame, text=f"Error loading detailed statistics: {e}", 
                     foreground="red").pack(pady=20)
    
    def update_recent_tab(self, project=None):
        """Update recent inspections tab"""
        try:
            # Create a treeview for recent inspections
            columns = ("timestamp", "barcode", "project", "status", "color")
            treeview = ttk.Treeview(self.recent_frame, columns=columns, show="headings")
            
            # Configure columns
            treeview.heading("timestamp", text="Timestamp")
            treeview.heading("barcode", text="Barcode")
            treeview.heading("project", text="Project")
            treeview.heading("status", text="Status")
            treeview.heading("color", text="Color")
            
            treeview.column("timestamp", width=150)
            treeview.column("barcode", width=150)
            treeview.column("project", width=200)
            treeview.column("status", width=100)
            treeview.column("color", width=100)
            
            # Add scrollbar
            scrollbar = ttk.Scrollbar(self.recent_frame, orient="vertical", command=treeview.yview)
            treeview.configure(yscrollcommand=scrollbar.set)
            
            # Pack widgets
            scrollbar.pack(side="right", fill="y")
            treeview.pack(fill="both", expand=True)
            
            # Get recent inspections
            inspections = self.db_logger.get_recent_inspections(100)
            
            # Filter by project if needed
            if project:
                inspections = [insp for insp in inspections if insp['project'] == project]
            
            # Add data to treeview
            for insp in inspections:
                status = "PASS" if insp['valid'] else "FAIL"
                color_status = "N/A"
                if insp['color_name']:
                    color_status = "OK" if insp['color_valid'] else "NG"
                
                # Format timestamp
                try:
                    timestamp = datetime.datetime.fromisoformat(insp['timestamp']).strftime('%Y-%m-%d %H:%M:%S')
                except:
                    timestamp = insp['timestamp']
                
                # Add row with color based on status
                item_id = treeview.insert("", "end", values=(
                    timestamp,
                    insp['barcode'] or "N/A",
                    insp['project'] or "Unknown",
                    status,
                    color_status
                ))
                
                # Apply color tag
                if insp['valid'] and (insp['color_valid'] or insp['color_name'] is None):
                    treeview.item(item_id, tags=("pass",))
                else:
                    treeview.item(item_id, tags=("fail",))
            
            # Configure tags
            treeview.tag_configure("pass", background="#e6ffe6")  # Light green
            treeview.tag_configure("fail", background="#ffe6e6")  # Light red
            
            # Double-click handler to view details
            treeview.bind("<Double-1>", self.on_inspection_double_click)
            
            # If no data
            if not inspections:
                ttk.Label(self.recent_frame, text="No recent inspection data.", 
                         font=('', 11, 'italic')).pack(pady=20)
            
        except Exception as e:
            print(f"Error updating recent inspections tab: {e}")
            ttk.Label(self.recent_frame, text=f"Error loading recent inspections: {e}", 
                     foreground="red").pack(pady=20)
    
    def on_inspection_double_click(self, event):
        """Handle double click on inspection row"""
        try:
            treeview = event.widget
            selected_id = treeview.selection()[0]
            values = treeview.item(selected_id)['values']
            
            # Get timestamp to find the inspection in the database
            timestamp_str = values[0]
            barcode = values[1]
            
            # Show inspection details dialog
            self.show_inspection_details(timestamp_str, barcode)
            
        except Exception as e:
            print(f"Error handling double click: {e}")
    
    def show_inspection_details(self, timestamp_str, barcode):
        """Show inspection details in a dialog"""
        try:
            # Get inspection ID from timestamp and barcode
            conn = self.db_logger._get_connection()
            cursor = conn.cursor()
            
            # Convert timestamp string back to ISO format
            try:
                timestamp = datetime.datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S').isoformat()
            except:
                timestamp = timestamp_str
            
            cursor.execute('''
            SELECT id FROM inspections
            WHERE timestamp = ? AND barcode = ?
            ''', (timestamp, barcode))
            
            row = cursor.fetchone()
            if not row:
                messagebox.showerror("Error", "Inspection not found in database.")
                return
                
            inspection_id = row[0]
            conn.close()
            
            # Get inspection details
            inspection = self.db_logger.get_inspection_details(inspection_id)
            
            # Create dialog window
            dialog = tk.Toplevel(self)
            dialog.title(f"Inspection Details - {inspection['barcode']}")
            dialog.geometry("600x500")
            dialog.transient(self.parent)
            dialog.grab_set()
            
            # Inspection details
            ttk.Label(dialog, text="Inspection Details", font=('', 12, 'bold')).pack(fill="x", pady=10, padx=10)
            
            details_frame = ttk.Frame(dialog, padding=10)
            details_frame.pack(fill="both", expand=True)
            
            # Basic details
            basic_frame = ttk.LabelFrame(details_frame, text="Basic Information", padding=10)
            basic_frame.pack(fill="x", pady=5)
            
            row = 0
            ttk.Label(basic_frame, text="Timestamp:").grid(row=row, column=0, sticky="w", padx=5, pady=2)
            ttk.Label(basic_frame, text=inspection['timestamp']).grid(row=row, column=1, sticky="w", padx=5, pady=2)
            
            row += 1
            ttk.Label(basic_frame, text="Barcode:").grid(row=row, column=0, sticky="w", padx=5, pady=2)
            ttk.Label(basic_frame, text=inspection['barcode'] or "Not detected").grid(row=row, column=1, sticky="w", padx=5, pady=2)
            
            row += 1
            ttk.Label(basic_frame, text="Project:").grid(row=row, column=0, sticky="w", padx=5, pady=2)
            ttk.Label(basic_frame, text=inspection['project'] or "Unknown").grid(row=row, column=1, sticky="w", padx=5, pady=2)
            
            row += 1
            ttk.Label(basic_frame, text="Status:").grid(row=row, column=0, sticky="w", padx=5, pady=2)
            status_text = "PASS" if inspection['valid'] else "FAIL"
            status_color = "green" if inspection['valid'] else "red"
            status_label = ttk.Label(basic_frame, text=status_text, foreground=status_color)
            status_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
            
            # Component counts
            counts_frame = ttk.LabelFrame(details_frame, text="Component Counts", padding=10)
            counts_frame.pack(fill="x", pady=5)
            self.logger.info(inspection)
            if 'component_counts' in inspection:
                row = 0
                for component, counts in inspection['component_counts'].items():
                    ttk.Label(counts_frame, text=f"{component.capitalize()}:").grid(row=row, column=0, sticky="w", padx=5, pady=2)
                    
                    count_text = f"{counts['actual']}/{counts['expected']}"
                    count_color = "green" if counts['actual'] >= counts['expected'] else "red"
                    count_label = ttk.Label(counts_frame, text=count_text, foreground=count_color)
                    count_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
                    
                    row += 1
            
            # Color information
            color_frame = ttk.LabelFrame(details_frame, text="Color Information", padding=10)
            color_frame.pack(fill="x", pady=5)
            
            row = 0
            ttk.Label(color_frame, text="Detected Color:").grid(row=row, column=0, sticky="w", padx=5, pady=2)
            ttk.Label(color_frame, text=inspection['color_name'] or "None").grid(row=row, column=1, sticky="w", padx=5, pady=2)
            
            # If we have color data
            if 'color_data' in inspection and inspection['color_data']:
                row += 1
                for component, data in inspection['color_data'].items():
                    ttk.Label(color_frame, text=f"{component.capitalize()} HSV:").grid(row=row, column=0, sticky="w", padx=5, pady=2)
                    hsv_text = f"H: {data['hsv'][0]}, S: {data['hsv'][1]}, V: {data['hsv'][2]}"
                    ttk.Label(color_frame, text=hsv_text).grid(row=row, column=1, sticky="w", padx=5, pady=2)
                    row += 1
            
            # Image if available
            if inspection['image_path'] and os.path.exists(inspection['image_path']):
                image_frame = ttk.LabelFrame(details_frame, text="Inspection Image", padding=10)
                image_frame.pack(fill="both", expand=True, pady=5)
                
                # Load and resize image
                from PIL import Image, ImageTk
                img = Image.open(inspection['image_path'])
                img.thumbnail((400, 300))
                photo = ImageTk.PhotoImage(img)
                
                # Display image
                img_label = ttk.Label(image_frame, image=photo)
                img_label.image = photo  # Keep a reference
                img_label.pack(pady=5)
                
                # Add button to open full image
                ttk.Button(image_frame, text="View Full Image", 
                          command=lambda: open_file(inspection['image_path'])).pack(pady=5)
            
            # Close button
            ttk.Button(dialog, text="Close", command=dialog.destroy).pack(pady=10)
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to show inspection details: {e}")
    
    def export_data(self):
        """Export statistics data to file"""
        try:
            # Get parameters
            period = self.period_var.get()
            project = None if self.project_var.get() == "All Projects" else self.project_var.get()
            
            # Calculate date range
            end_date = datetime.date.today()
            
            if period == "Today":
                start_date = end_date
                period_str = "today"
            elif period == "Yesterday":
                start_date = end_date - datetime.timedelta(days=1)
                end_date = start_date
                period_str = "yesterday"
            elif period == "Last 7 Days":
                start_date = end_date - datetime.timedelta(days=6)
                period_str = "last7days"
            elif period == "Last 30 Days":
                start_date = end_date - datetime.timedelta(days=29)
                period_str = "last30days"
            else:  # All Time
                start_date = None
                period_str = "alltime"
            
            # Create export filename
            timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            project_str = project.replace(" ", "_") if project else "all_projects"
            filename = f"inspection_data_{project_str}_{period_str}_{timestamp}.json"
            
            # Ask for save location
            filepath = filedialog.asksaveasfilename(
                defaultextension=".json",
                filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
                initialfile=filename
            )
            
            if not filepath:
                return
            
            # Export data
            result = self.db_logger.export_data(filepath, start_date, end_date, project)
            
            if result:
                messagebox.showinfo("Success", f"Data exported successfully to {filepath}")
            else:
                messagebox.showerror("Error", "Failed to export data")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to export data: {e}")


if __name__ == "__main__":
    # For testing the module directly
    import sys
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from config_manager import ConfigManager
    from database_logger import DatabaseLogger
    
    root = tk.Tk()
    root.title("Inspection Statistics")
    root.geometry("800x600")
    
    config_manager = ConfigManager()
    db_logger = DatabaseLogger(config_manager)
    
    stats_frame = StatisticsFrame(root, db_logger)
    stats_frame.pack(fill="both", expand=True)
    
    root.mainloop()