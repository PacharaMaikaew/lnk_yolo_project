#src/database_logger.py
import sqlite3
import os
import time
import datetime
import shutil
from pathlib import Path
import json

class DatabaseLogger:
    """Logs detection results to a SQLite database"""
    
    def __init__(self, config_manager):
        """Initialize with configuration manager"""
        self.config_manager = config_manager
        self.db_config = config_manager.get_database_config()
        self.db_path = self.db_config["path"]
        
        # Create directories if they don't exist
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
        # Initialize database
        self._init_db()
        
        # Check if backup is needed
        if self.db_config["auto_backup"]:
            self._check_backup()
    
    def _init_db(self):
        """Initialize database tables"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Create inspections table (main log)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS inspections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            barcode TEXT,
            project TEXT,
            valid INTEGER NOT NULL,
            color_name TEXT,
            color_valid INTEGER,
            image_path TEXT,
            notes TEXT
        )
        ''')
        
        # Create component_counts table (details for each inspection)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS component_counts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inspection_id INTEGER NOT NULL,
            component_type TEXT NOT NULL,
            expected_count INTEGER NOT NULL,
            actual_count INTEGER NOT NULL,
            FOREIGN KEY (inspection_id) REFERENCES inspections (id)
        )
        ''')
        
        # Create color_data table
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS color_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inspection_id INTEGER NOT NULL,
            component_type TEXT NOT NULL,
            h INTEGER NOT NULL,
            s INTEGER NOT NULL,
            v INTEGER NOT NULL,
            color_name TEXT,
            FOREIGN KEY (inspection_id) REFERENCES inspections (id)
        )
        ''')
        
        # Create system_events table
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS system_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            event_type TEXT NOT NULL,
            description TEXT NOT NULL
        )
        ''')
        
        # Create statistics table
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS statistics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            project TEXT NOT NULL,
            inspections_total INTEGER NOT NULL,
            inspections_valid INTEGER NOT NULL,
            most_common_failure TEXT
        )
        ''')
        
        conn.commit()
        conn.close()
    
    def _get_connection(self):
        """Get database connection"""
        return sqlite3.connect(self.db_path)
    
    def _check_backup(self):
        """Check if database backup is needed"""
        # Check if backup directory exists
        backup_dir = Path(os.path.dirname(self.db_path)) / "backups"
        os.makedirs(backup_dir, exist_ok=True)
        
        # Check last backup date
        last_backup_file = backup_dir / "last_backup.txt"
        backup_needed = True
        
        if os.path.exists(last_backup_file):
            with open(last_backup_file, "r") as f:
                try:
                    last_backup = datetime.datetime.strptime(f.read().strip(), "%Y-%m-%d")
                    days_since_backup = (datetime.datetime.now() - last_backup).days
                    
                    if days_since_backup < self.db_config["backup_interval_days"]:
                        backup_needed = False
                except:
                    # Invalid date format, do backup
                    backup_needed = True
        
        if backup_needed and os.path.exists(self.db_path):
            self._backup_database()
    
    def _backup_database(self):
        """Create a backup of the database"""
        backup_dir = Path(os.path.dirname(self.db_path)) / "backups"
        os.makedirs(backup_dir, exist_ok=True)
        
        # Create timestamped backup filename
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"inspection_log_backup_{timestamp}.db"
        backup_path = backup_dir / backup_filename
        
        # Copy database file
        shutil.copy2(self.db_path, backup_path)
        
        # Update last backup date
        with open(backup_dir / "last_backup.txt", "w") as f:
            f.write(datetime.datetime.now().strftime("%Y-%m-%d"))
        
        # Log backup event
        self.log_system_event("BACKUP", f"Database backed up to {backup_filename}")
        
        # Delete old backups (keep last 10)
        self._clean_old_backups(backup_dir)
    
    def _clean_old_backups(self, backup_dir):
        """Clean old backups, keeping only the most recent ones"""
        backup_files = list(backup_dir.glob("inspection_log_backup_*.db"))
        backup_files.sort(key=os.path.getmtime)
        
        # Keep only the 10 most recent backups
        if len(backup_files) > 10:
            for old_file in backup_files[:-10]:
                os.remove(old_file)
    
    def log_inspection(self, barcode, project, valid, color_name, color_valid, 
                      component_counts, hsv_values=None, image_path=None, notes=None):
        """
        Log inspection result to database
        
        Args:
            barcode: Scanned barcode
            project: Detected project
            valid: Whether all components are valid (boolean)
            color_name: Detected color name
            color_valid: Whether color is valid for project (boolean)
            component_counts: Dict of {component_type: {'expected': count, 'actual': count}}
            hsv_values: Dict of {component_type: (h, s, v)}
            image_path: Path to saved image if any
            notes: Additional notes
        
        Returns:
            Inspection ID
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Insert into inspections table
        cursor.execute('''
        INSERT INTO inspections (timestamp, barcode, project, valid, color_name, color_valid, image_path, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            datetime.datetime.now().isoformat(),
            barcode,
            project,
            1 if valid else 0,
            color_name,
            1 if color_valid else 0,
            image_path,
            notes
        ))
        
        inspection_id = cursor.lastrowid
        
        # Insert component counts
        for component_type, counts in component_counts.items():
            cursor.execute('''
            INSERT INTO component_counts (inspection_id, component_type, expected_count, actual_count)
            VALUES (?, ?, ?, ?)
            ''', (
                inspection_id,
                component_type,
                counts['expected'],
                counts['actual']
            ))
        
        # Insert color data if available
        if hsv_values:
            for component_type, hsv in hsv_values.items():
                h, s, v = hsv
                detected_color = self.config_manager.identify_color(hsv)
                
                cursor.execute('''
                INSERT INTO color_data (inspection_id, component_type, h, s, v, color_name)
                VALUES (?, ?, ?, ?, ?, ?)
                ''', (
                    inspection_id,
                    component_type,
                    h, s, v,
                    detected_color
                ))
        
        conn.commit()
        conn.close()
        
        # Update daily statistics
        self.update_statistics(project)
        color_valid_check = color_valid if color_name is not None else True
        overall_passed = valid and color_valid_check
        
        # Send result to API if barcode exists
        if barcode:
            self.report_inspection_result(barcode, overall_passed)
        
        return inspection_id
    
    def log_system_event(self, event_type, description):
        """
        Log system event
        
        Args:
            event_type: Type of event (e.g., ERROR, WARNING, INFO)
            description: Event description
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute('''
        INSERT INTO system_events (timestamp, event_type, description)
        VALUES (?, ?, ?)
        ''', (
            datetime.datetime.now().isoformat(),
            event_type,
            description
        ))
        
        conn.commit()
        conn.close()
    
    def update_statistics(self, project):
        """
        Update daily statistics for a project
        
        Args:
            project: Project name
        """
        today = datetime.date.today().isoformat()
        
        # Ensure project is not None to avoid database constraint errors
        if project is None:
            project = "Unknown"
        
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Count total and valid inspections for today
        cursor.execute('''
        SELECT COUNT(*), SUM(valid)
        FROM inspections
        WHERE date(timestamp) = ? AND project = ?
        ''', (today, project))
        
        total, valid = cursor.fetchone()
        valid = valid or 0  # Handle None
        
        # Find most common failure
        cursor.execute('''
        SELECT component_type, COUNT(*) as failure_count
        FROM component_counts
        JOIN inspections ON component_counts.inspection_id = inspections.id
        WHERE date(inspections.timestamp) = ? 
        AND inspections.project = ?
        AND component_counts.expected_count > component_counts.actual_count
        GROUP BY component_type
        ORDER BY failure_count DESC
        LIMIT 1
        ''', (today, project))
        
        failure_result = cursor.fetchone()
        most_common_failure = failure_result[0] if failure_result else "None"
        
        # Check if entry already exists for today
        cursor.execute('''
        SELECT id FROM statistics
        WHERE date = ? AND project = ?
        ''', (today, project))
        
        existing = cursor.fetchone()
        
        if existing:
            # Update existing entry
            cursor.execute('''
            UPDATE statistics
            SET inspections_total = ?, inspections_valid = ?, most_common_failure = ?
            WHERE id = ?
            ''', (total, valid, most_common_failure, existing[0]))
        else:
            # Insert new entry
            cursor.execute('''
            INSERT INTO statistics (date, project, inspections_total, inspections_valid, most_common_failure)
            VALUES (?, ?, ?, ?, ?)
            ''', (today, project, total, valid, most_common_failure))
        
        conn.commit()
        conn.close()
        
    def report_inspection_result(self, barcode, passed):
        """
        Report inspection result to the API if enabled
        
        Args:
            barcode: Barcode/serial number
            passed: Whether the inspection passed
            
        Returns:
            Boolean indicating success or None if API not enabled
        """
        # Check if API client is available
        if hasattr(self.config_manager, 'api_client') and self.config_manager.api_client:
            # Send result to API
            return self.config_manager.api_client.update_inspection_result(barcode, passed)
        
        return None

    def get_recent_inspections(self, limit=100):
        """
        Get recent inspections
        
        Args:
            limit: Maximum number of inspections to return
            
        Returns:
            List of inspection records
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute('''
        SELECT id, timestamp, barcode, project, valid, color_name, color_valid, image_path
        FROM inspections
        ORDER BY timestamp DESC
        LIMIT ?
        ''', (limit,))
        
        results = cursor.fetchall()
        
        # Convert to list of dictionaries
        inspections = []
        for row in results:
            inspections.append({
                'id': row[0],
                'timestamp': row[1],
                'barcode': row[2],
                'project': row[3],
                'valid': bool(row[4]),
                'color_name': row[5],
                'color_valid': bool(row[6]),
                'image_path': row[7]
            })
        
        conn.close()
        return inspections
    
    def get_inspection_details(self, inspection_id):
        """
        Get details for a specific inspection
        
        Args:
            inspection_id: Inspection ID
            
        Returns:
            Dictionary with inspection details
        """
        conn = self._get_connection()
        conn.row_factory = sqlite3.Row  # Return results as dictionaries
        cursor = conn.cursor()
        
        # Get inspection record
        cursor.execute('''
        SELECT * FROM inspections WHERE id = ?
        ''', (inspection_id,))
        
        inspection = dict(cursor.fetchone())
        
        # Get component counts
        cursor.execute('''
        SELECT component_type, expected_count, actual_count
        FROM component_counts
        WHERE inspection_id = ?
        ''', (inspection_id,))
        
        component_counts = {}
        for row in cursor.fetchall():
            component_counts[row['component_type']] = {
                'expected': row['expected_count'],
                'actual': row['actual_count']
            }
        
        inspection['component_counts'] = component_counts
        
        # Get color data
        cursor.execute('''
        SELECT component_type, h, s, v, color_name
        FROM color_data
        WHERE inspection_id = ?
        ''', (inspection_id,))
        
        color_data = {}
        for row in cursor.fetchall():
            color_data[row['component_type']] = {
                'hsv': (row['h'], row['s'], row['v']),
                'color_name': row['color_name']
            }
        
        inspection['color_data'] = color_data
        
        conn.close()
        return inspection
    
    def get_daily_statistics(self, start_date=None, end_date=None):
        """
        Get daily statistics for a date range
        
        Args:
            start_date: Start date (ISO format string or datetime.date)
            end_date: End date (ISO format string or datetime.date)
            
        Returns:
            List of statistics records
        """
        if start_date is None:
            start_date = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
        elif isinstance(start_date, datetime.date):
            start_date = start_date.isoformat()
            
        if end_date is None:
            end_date = datetime.date.today().isoformat()
        elif isinstance(end_date, datetime.date):
            end_date = end_date.isoformat()
        
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute('''
        SELECT date, project, inspections_total, inspections_valid, most_common_failure
        FROM statistics
        WHERE date BETWEEN ? AND ?
        ORDER BY date DESC, project
        ''', (start_date, end_date))
        
        results = cursor.fetchall()
        
        # Convert to list of dictionaries
        statistics = []
        for row in results:
            statistics.append({
                'date': row[0],
                'project': row[1],
                'inspections_total': row[2],
                'inspections_valid': row[3],
                'most_common_failure': row[4],
                'pass_rate': (row[3] / row[2] * 100) if row[2] > 0 else 0
            })
        
        conn.close()
        return statistics
    
    def get_project_statistics(self, project, days=30):
        """
        Get statistics for a specific project over the last n days
        
        Args:
            project: Project name
            days: Number of days to look back
            
        Returns:
            Dictionary with project statistics
        """
        start_date = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
        
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Get inspection counts
        cursor.execute('''
        SELECT COUNT(*) as total, SUM(valid) as valid
        FROM inspections
        WHERE date(timestamp) >= ? AND project = ?
        ''', (start_date, project))
        
        row = cursor.fetchone()
        total_inspections = row[0] or 0
        valid_inspections = row[1] or 0
        
        # Get most common failures
        cursor.execute('''
        SELECT component_type, COUNT(*) as failure_count
        FROM component_counts
        JOIN inspections ON component_counts.inspection_id = inspections.id
        WHERE date(inspections.timestamp) >= ? 
          AND inspections.project = ?
          AND component_counts.expected_count > component_counts.actual_count
        GROUP BY component_type
        ORDER BY failure_count DESC
        ''', (start_date, project))
        
        failures = {}
        for component_type, count in cursor.fetchall():
            failures[component_type] = count
        
        # Get color failures
        cursor.execute('''
        SELECT color_name, COUNT(*) as failure_count
        FROM inspections
        WHERE date(timestamp) >= ? 
          AND project = ?
          AND color_valid = 0
          AND color_name IS NOT NULL
        GROUP BY color_name
        ORDER BY failure_count DESC
        ''', (start_date, project))
        
        color_failures = {}
        for color_name, count in cursor.fetchall():
            color_failures[color_name] = count
        
        # Calculate daily pass rates
        cursor.execute('''
        SELECT date(timestamp) as day, COUNT(*) as total, SUM(valid) as valid
        FROM inspections
        WHERE date(timestamp) >= ? AND project = ?
        GROUP BY day
        ORDER BY day
        ''', (start_date, project))
        
        daily_rates = []
        for day, day_total, day_valid in cursor.fetchall():
            day_valid = day_valid or 0
            pass_rate = (day_valid / day_total * 100) if day_total > 0 else 0
            daily_rates.append({
                'date': day,
                'total': day_total,
                'valid': day_valid,
                'pass_rate': pass_rate
            })
        
        conn.close()
        
        return {
            'project': project,
            'period_days': days,
            'total_inspections': total_inspections,
            'valid_inspections': valid_inspections,
            'pass_rate': (valid_inspections / total_inspections * 100) if total_inspections > 0 else 0,
            'component_failures': failures,
            'color_failures': color_failures,
            'daily_rates': daily_rates
        }
    
    def export_data(self, export_path, start_date=None, end_date=None, project=None):
        """
        Export data to JSON file
        
        Args:
            export_path: Path to export file
            start_date: Start date (ISO format string)
            end_date: End date (ISO format string)
            project: Project name to filter by
            
        Returns:
            Boolean indicating success
        """
        if start_date is None:
            start_date = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
            
        if end_date is None:
            end_date = datetime.date.today().isoformat()
        
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Build the query
        query = '''
        SELECT i.id, i.timestamp, i.barcode, i.project, i.valid, i.color_name, i.color_valid,
               i.image_path, i.notes
        FROM inspections i
        WHERE date(i.timestamp) BETWEEN ? AND ?
        '''
        
        params = [start_date, end_date]
        
        if project:
            query += ' AND i.project = ?'
            params.append(project)
        
        query += ' ORDER BY i.timestamp DESC'
        
        cursor.execute(query, params)
        
        inspection_rows = cursor.fetchall()
        inspections = []
        
        for row in inspection_rows:
            inspection_id = row[0]
            
            # Get component counts
            cursor.execute('''
            SELECT component_type, expected_count, actual_count
            FROM component_counts
            WHERE inspection_id = ?
            ''', (inspection_id,))
            
            component_counts = {}
            for cc_row in cursor.fetchall():
                component_counts[cc_row[0]] = {
                    'expected': cc_row[1],
                    'actual': cc_row[2]
                }
            
            # Get color data
            cursor.execute('''
            SELECT component_type, h, s, v, color_name
            FROM color_data
            WHERE inspection_id = ?
            ''', (inspection_id,))
            
            color_data = {}
            for cd_row in cursor.fetchall():
                color_data[cd_row[0]] = {
                    'hsv': [cd_row[1], cd_row[2], cd_row[3]],
                    'color_name': cd_row[4]
                }
            
            inspections.append({
                'id': row[0],
                'timestamp': row[1],
                'barcode': row[2],
                'project': row[3],
                'valid': bool(row[4]),
                'color_name': row[5],
                'color_valid': bool(row[6]),
                'image_path': row[7],
                'notes': row[8],
                'component_counts': component_counts,
                'color_data': color_data
            })
        
        conn.close()
        
        # Export to JSON
        try:
            os.makedirs(os.path.dirname(export_path), exist_ok=True)
            with open(export_path, 'w') as f:
                json.dump({
                    'export_date': datetime.datetime.now().isoformat(),
                    'start_date': start_date,
                    'end_date': end_date,
                    'project': project,
                    'inspection_count': len(inspections),
                    'inspections': inspections
                }, f, indent=2)
            return True
        except Exception as e:
            print(f"Error exporting data: {e}")
            return False