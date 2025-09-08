# src/config_manager.py
import json
import os
import shutil
import logging
from pathlib import Path
from tkinter import simpledialog 

# Import API client
from src.api_client import APIClient

class ConfigManager:
    """Manages configuration for the detection system"""
    
    def __init__(self, config_path="config/config.json"):
        """Initialize with a config file path"""
        self.logger = logging.getLogger('inspection_system.config_manager')
        self.config_path = config_path
        self.load_config()
        
        # Initialize API client if API settings are configured
        self.api_client = None
        if 'api' in self.config and self.config['api'].get('enabled', False):
            self.logger.info("Initializing API client for project lookup")
            self.api_client = APIClient(self.config['api'])
    
    def get(self, key: str, default=None):
        """
        Return the raw value from the loaded JSON, or default if missing.
        """
        return self.config.get(key, default)
    
    def get_bool(self, key: str, default: bool=False) -> bool:
        val = self.config.get(key, default)
        return bool(val)
    
    def load_config(self):
        """Load configuration from file"""
        try:
            if os.path.exists(self.config_path):
                with open(self.config_path, 'r') as f:
                    self.config = json.load(f)
            else:
                # Create directory if it doesn't exist
                os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
                # Default configuration if file doesn't exist
                self.config = self.get_default_config()
                self.save_config()
        except Exception as e:
            self.logger.error(f"Error loading configuration: {e}")
            self.config = self.get_default_config()
    
    def save_config(self):
        """Save configuration to file"""
        try:
            os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
            with open(self.config_path, 'w') as f:
                json.dump(self.config, f, indent=4)
            return True
        except Exception as e:
            self.logger.error(f"Error saving configuration: {e}")
            return False
    
    def export_config(self, export_path):
        """Export configuration to a different file"""
        try:
            os.makedirs(os.path.dirname(export_path), exist_ok=True)
            with open(export_path, 'w') as f:
                json.dump(self.config, f, indent=4)
            return True
        except Exception as e:
            self.logger.error(f"Error exporting configuration: {e}")
            return False
    
    def import_config(self, import_path):
        """Import configuration from a different file"""
        try:
            with open(import_path, 'r') as f:
                self.config = json.load(f)
            self.save_config()
            
            # Reinitialize API client if configuration changed
            if 'api' in self.config and self.config['api'].get('enabled', False):
                self.api_client = APIClient(self.config['api'])
            else:
                self.api_client = None
                
            return True
        except Exception as e:
            self.logger.error(f"Error importing configuration: {e}")
            return False
    
    def get_default_config(self):
        """Generate default configuration"""
        return {
            "model": {
                "path": "/home/robot_mc/dev/vision-software-platform/2025-02-19-11n-37-12-1280-16-500.pt",
                "confidence": 0.45
            },
            "camera": {
                "capture_shape": [4608, 2592],
                "resize_shape": [1280, 720],
                "transform": {"vflip": True, "hflip": False}
            },
            "classes": {
                "spacer": 0,
                "sticker": 1,
                "label": 2
            },
            "barcode": {
                "length": 8,
                "max_rotation_angle": 25,
                "rotation_step": 1
            },
            "database": {
                "path": "data/inspection_log.db",
                "auto_backup": True,
                "backup_interval_days": 7
            },
            "api": {
                "enabled": False,
                "api_url": "https://api.example.com",
                "auth_endpoint": "/auth",
                "project_endpoint": "/projects/barcode",
                "username": "",
                "password": "",
                "token_cache_file": "data/token_cache.json",
                "project_cache_file": "data/project_cache.json",
                "project_cache_duration": 24  # hours
            },
            "unknown_barcode_handling": {
                "C155E": "RCU GEN 2 NAVISTAR 434MHz [TLA]",
                "B569E": "RCU Gen2 Repeater Isuzu 434Mhz",
                "BE09E": "RCU Gen2 Autolocation Isuzu 315",
                "C5E9E": "RCU Gen2 KB",
                "C559E": "RCU Gen2 FORD"
            },
            "projects": {
                "RCU GEN 2 434 [19-010-0000-B2]": {
                    "color": "Yellow",
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU GEN2 DTC FULL [20-109-0000-B2]": {
                    "color": "Blue",
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU Gen2 Repeater Isuzu 434Mhz": {
                    "color": "Brown",
                    "label_count": 3,
                    "spacer_count": 3,
                    "prefix_patterns": ["B569E"]
                },
                "RCU Gen2 Autolocation Isuzu 434Mhz": {
                    "color": "Purple",
                    "label_count": 3,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU Gen2 Repeater Isuzu 315": {
                    "color": "Orange",
                    "label_count": 3,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU Gen2 Autolocation Isuzu 315": {
                    "color": "Green",
                    "label_count": 3,
                    "spacer_count": 3,
                    "prefix_patterns": ["BE09E"]
                },
                "RCU Gen2 Repeater DTNA": {
                    "color": "Light green",
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU Gen2 FORD": {
                    "color": None,
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": ["C559E"]
                },
                "RCU Gen2 Autolocation DTNA": {
                    "color": "Pink",
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU Gen2 R141": {
                    "color": "Light blue",
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU Gen2 KB": {
                    "color": None,
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": ["C5E9E"]
                },
                "RCU Gen2 Truck 250Kb": {
                    "color": None,
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU Gen2 Truck 500Kb": {
                    "color": None,
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "TLA RCU Gen2 Haldex": {
                    "color": None,
                    "label_count": 3,
                    "spacer_count": 3,
                    "prefix_patterns": []
                },
                "RCU GEN 2 NAVISTAR 434MHz [TLA]": {
                    "color": "Pink",
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": ["C155E"]
                },
                "Navistar RF repeater": {
                    "color": "Dark brown",
                    "label_count": 2,
                    "spacer_count": 3,
                    "prefix_patterns": []
                }
            },
            "colors": {
                "Crimson Red": {"h": [0, 8], "s": [150, 255], "v": [100, 255]},
                "Pink": {"h": [15, 25], "s": [50, 255], "v": [100, 255]},
                "Brown": {"h": [12, 18], "s": [150, 255], "v": [0, 100]},
                "Dark Brown": {"h": [10, 20], "s": [100, 255], "v": [50, 100]},
                "Yellow": {"h": [25, 40], "s": [150, 255], "v": [100, 255]},
                "Blue": {"h": [100, 130], "s": [150, 255], "v": [100, 255]},
                "Light Blue": {"h": [90, 110], "s": [0, 150], "v": [150, 255]},
                "Purple": {"h": [130, 155], "s": [150, 255], "v": [100, 255]},
                "Orange": {"h": [15, 25], "s": [150, 255], "v": [150, 255]},
                "Green": {"h": [50, 65], "s": [0, 150], "v": [0, 150]},
                "Light Green": {"h": [60, 90], "s": [50, 150], "v": [100, 255]}
            }
        }
    
    def get_project_specs(self, project_name):
        """Get specifications for a given project"""
        if project_name in self.config["projects"]:
            project = self.config["projects"][project_name]
            return project["color"], project["label_count"]
        return None, 2  # Default values
    
    def get_project_from_barcode(self, barcode):
        """
        Determine project from barcode and return complete configuration
        
        Args:
            barcode: Scanned barcode string
            
        Returns:
            Tuple of (project_name, project_config) or (None, default_config)
        """
        # Default configuration for unknown barcodes
        default_config = {
            "color": None,
            "label_count": 2,
            "spacer_count": 99
        }
        
        # If no barcode provided, return default
        if not barcode:
            return None, default_config
            
        # First, try to get project from API if enabled
        if self.api_client:
            try:
                self.logger.debug(f"Looking up barcode {barcode} via API")
                project_name, project_config = self.api_client.get_project_by_barcode(barcode)
                
                # If API returned valid project data, use it
                if project_name:
                    self.logger.info(f"Found project for barcode {barcode} via API: {project_name}")
                    return project_name, project_config
                    
                # If API is enabled but no match was found, continue with local lookup
                self.logger.debug(f"API did not find a match for barcode {barcode}, falling back to local config")
                
            except Exception as e:
                self.logger.error(f"Error looking up barcode via API: {e}")
                # Continue with local lookup if API fails
        
        # Check each project for matching prefix
        for project_name, project_data in self.config["projects"].items():
            for prefix in project_data["prefix_patterns"]:
                if barcode.startswith(prefix):
                    # Return both project name and complete configuration
                    return project_name, project_data
        
        # If barcode doesn't match any known patterns, check if we have
        # a special mapping for unknown barcodes
        if "unknown_barcode_handling" in self.config:
            # Try to match on first few characters
            for prefix_length in range(min(len(barcode), 5), 0, -1):
                prefix = barcode[:prefix_length]
                if prefix in self.config["unknown_barcode_handling"]:
                    project_name = self.config["unknown_barcode_handling"][prefix]
                    if project_name in self.config["projects"]:
                        self.logger.info(f"Matched barcode {barcode} to project {project_name} via unknown_barcode_handling")
                        return project_name, self.config["projects"][project_name]
        
        # If we get here, no match was found
        self.logger.warning(f"No project mapping found for barcode: {barcode}")
        return None, default_config
    
    def get_barcode_config(self):
        """Get barcode scanning configuration"""
        return self.config["barcode"]
    
    def get_class_indices(self):
        """Get class indices for object detection"""
        return self.config["classes"]
    
    def get_model_config(self):
        """Get model configuration"""
        return self.config["model"]
    
    def get_camera_config(self):
        """Get camera configuration"""
        return self.config["camera"]
    
    def get_database_config(self):
        """Get database configuration"""
        return self.config["database"]
    
    def get_api_config(self):
        """Get API configuration"""
        return self.config.get("api", {"enabled": False})
    
    def identify_color(self, hsv_value):
        """Identify color name from HSV value"""
        h, s, v = hsv_value
        
        for color_name, ranges in self.config["colors"].items():
            h_range = ranges["h"]
            s_range = ranges["s"]
            v_range = ranges["v"]
            
            if (h_range[0] <= h <= h_range[1] and 
                s_range[0] <= s <= s_range[1] and 
                v_range[0] <= v <= v_range[1]):
                return color_name
                
        return "Unknown"
    
    def add_project(self, name, color, label_count, spacer_count=3, prefix_patterns=None):
        """Add a new project configuration"""
        if prefix_patterns is None:
            prefix_patterns = []
            
        self.config["projects"][name] = {
            "color": color,
            "label_count": label_count,
            "spacer_count": spacer_count,
            "prefix_patterns": prefix_patterns
        }
        return self.save_config()
    
    def update_project(self, name, color=None, label_count=None, spacer_count=None, prefix_patterns=None):
        """Update an existing project configuration"""
        if name not in self.config["projects"]:
            return False
            
        if color is not None:
            self.config["projects"][name]["color"] = color
            
        if label_count is not None:
            self.config["projects"][name]["label_count"] = label_count
            
        if spacer_count is not None:
            self.config["projects"][name]["spacer_count"] = spacer_count
            
        if prefix_patterns is not None:
            self.config["projects"][name]["prefix_patterns"] = prefix_patterns
            
        return self.save_config()
    
    def update_project_full(self, project_name, project_config):
        """
        Update complete project configuration
        
        Args:
            project_name: Name of the project
            project_config: Complete project configuration dictionary
            
        Returns:
            bool: Success status
        """
        try:
            if "projects" not in self.config:
                self.config["projects"] = {}
            
            # Update the project configuration
            self.config["projects"][project_name] = project_config
            
            # Save to file
            success = self.save_config()
            
            if success:
                self.logger.info(f"Updated project '{project_name}' with full configuration")
            else:
                self.logger.error(f"Failed to save updated project '{project_name}'")
            
            return success
            
        except Exception as e:
            self.logger.error(f"Error updating project '{project_name}': {e}")
            return False
        
    def get_project_pcb_configuration(self, project_name):
        """Get PCB configuration for a specific project"""
        try:
            projects = self.get_all_projects()
            project = projects.get(project_name, {})
            
            return {
                'dual_pcb': project.get('dual_pcb', False),
                'dual_serial_support': project.get('dual_serial_support', False),
                'pcb1_enabled': project.get('pcb1_enabled', True),
                'pcb2_enabled': project.get('pcb2_enabled', True)
            }
            
        except Exception as e:
            self.logger.error(f"Error getting PCB configuration for project '{project_name}': {e}")
            return {
                'dual_pcb': False,
                'dual_serial_support': False,
                'pcb1_enabled': True,
                'pcb2_enabled': True
            }
    
    def update_project_pcb_settings(self, project_name, dual_pcb=None, dual_serial_support=None, 
                                   pcb1_enabled=None, pcb2_enabled=None):
        """
        Update only PCB-related settings for a project
        
        Args:
            project_name: Name of the project
            dual_pcb: Enable dual PCB mode (optional)
            dual_serial_support: Enable dual serial support (optional)  
            pcb1_enabled: Enable PCB1 inspection (optional)
            pcb2_enabled: Enable PCB2 inspection (optional)
            
        Returns:
            bool: Success status
        """
        try:
            projects = self.get_all_projects()
            if project_name not in projects:
                self.logger.error(f"Project '{project_name}' not found")
                return False
            
            project_config = projects[project_name].copy()
            
            # Update only provided fields
            if dual_pcb is not None:
                project_config['dual_pcb'] = dual_pcb
            if dual_serial_support is not None:
                project_config['dual_serial_support'] = dual_serial_support
            if pcb1_enabled is not None:
                project_config['pcb1_enabled'] = pcb1_enabled
            if pcb2_enabled is not None:
                project_config['pcb2_enabled'] = pcb2_enabled
            
            # Validation: ensure at least one PCB is enabled if dual_pcb is True
            if project_config.get('dual_pcb', False):
                if not project_config.get('pcb1_enabled', True) and not project_config.get('pcb2_enabled', True):
                    project_config['pcb1_enabled'] = True  # Force at least PCB1
                    self.logger.warning(f"Forced PCB1 enabled for project '{project_name}' - at least one PCB must be enabled")
            
            return self.update_project_full(project_name, project_config)
            
        except Exception as e:
            self.logger.error(f"Error updating PCB settings for project '{project_name}': {e}")
            return False
        
    def get_project_inspection_mode(self, project_name):
        """
        Get the inspection mode for a project based on PCB configuration
        Modified: Single PCB now uses dual_pcb=true, dual_serial=false
        """
        try:
            pcb_config = self.get_project_pcb_configuration(project_name)
            
            dual_pcb = pcb_config['dual_pcb']
            dual_serial = pcb_config['dual_serial_support']
            pcb1_enabled = pcb_config['pcb1_enabled']
            pcb2_enabled = pcb_config['pcb2_enabled']
            
            # Get project details
            projects = self.get_all_projects()
            project_data = projects.get(project_name, {})
            customer = project_data.get('customer', 'AXC')
            
            if pcb1_enabled and pcb2_enabled and dual_serial:
                # Both PCBs with dual serial
                mode = "dual_pcb_dual_serial"
                description = f"Dual Serial Mode ({customer}): Scan 2 barcodes, inspect both PCBs"
                scan_count = 2
            elif pcb1_enabled and pcb2_enabled:
                # Both PCBs with single barcode
                mode = "dual_pcb_single_serial"
                description = f"Dual PCB ({customer}): Inspect both PCB1 and PCB2 with same barcode"
                scan_count = 1
            elif pcb1_enabled and not pcb2_enabled:
                # ✅ CHANGED: PCB1 only now uses dual structure
                mode = "pcb1_only_dual"
                description = f"PCB1 Only Dual Mode ({customer}): Scan PCB1, PCB2 marked as NG"
                scan_count = 1
            elif not pcb1_enabled and pcb2_enabled:
                # ✅ CHANGED: PCB2 only now uses dual structure
                mode = "pcb2_only_dual"
                description = f"PCB2 Only Dual Mode ({customer}): Scan PCB2, PCB1 marked as NG"
                scan_count = 1
            else:
                # Standard single PCB mode (legacy)
                mode = "single_pcb"
                description = f"Single PCB mode ({customer}) - standard inspection"
                scan_count = 1
            
            return {
                'mode': mode,
                'description': description,
                'scan_count': scan_count,
                'dual_pcb': dual_pcb,
                'dual_serial': dual_serial,
                'pcb1_enabled': pcb1_enabled,
                'pcb2_enabled': pcb2_enabled,
                'customer': customer,
                'project_name': project_name
            }
            
        except Exception as e:
            self.logger.error(f"Error getting inspection mode for project '{project_name}': {e}")
            return {
                'mode': 'error',
                'description': 'Error determining inspection mode',
                'scan_count': 1,
                'dual_pcb': False,
                'dual_serial': False,
                'pcb1_enabled': True,
                'pcb2_enabled': True,
                'customer': 'AXC',
                'project_name': project_name
            }
        
    def get_pcb_coordinates(self, project_name=None):
        """
        Get PCB coordinates from config
        
        Args:
            project_name: Optional project name to get coordinates from specific project
            
        Returns:
            dict: PCB coordinates {'pcb1': (x,y,w,h), 'pcb2': (x,y,w,h)}
        """
        try:
            # If project name is provided, get coordinates from that project
            if project_name:
                projects = self.config.get('projects', {})
                project_config = projects.get(project_name, {})
                pcb_coords = project_config.get('pcb_coordinates', {})
                
                if pcb_coords:
                    # Convert list format to tuple format
                    result = {}
                    for pcb_name, coords in pcb_coords.items():
                        if isinstance(coords, list) and len(coords) == 4:
                            result[pcb_name] = tuple(coords)
                        else:
                            result[pcb_name] = coords
                    return result
            
            # Default coordinates (fallback or when no project specified)
            # Try to get from first project that has coordinates
            projects = self.config.get('projects', {})
            for project_name, project_config in projects.items():
                pcb_coords = project_config.get('pcb_coordinates', {})
                if pcb_coords:
                    result = {}
                    for pcb_name, coords in pcb_coords.items():
                        if isinstance(coords, list) and len(coords) == 4:
                            result[pcb_name] = tuple(coords)
                        else:
                            result[pcb_name] = coords
                    return result
            
            # Ultimate fallback coordinates
            return {
                'pcb1': (1458, 1357, 272, 155),
                'pcb2': (3560, 1322, 272, 155)
            }
            
        except Exception as e:
            self.logger.error(f"Error getting PCB coordinates: {e}")
            # Return default coordinates on error
            return {
                'pcb1': (1458, 1357, 272, 155),
                'pcb2': (3560, 1322, 272, 155)
            }
        
    def get_project_pcb_coordinates(self, project_name):
        """
        Get PCB coordinates for a specific project
        
        Args:
            project_name: Name of the project
            
        Returns:
            dict: PCB coordinates for the project
        """
        return self.get_pcb_coordinates(project_name)

    def delete_project(self, name):
        """Delete a project configuration"""
        if name in self.config["projects"]:
            del self.config["projects"][name]
            return self.save_config()
        return False
    
    def add_color(self, name, h_range, s_range, v_range):
        """Add a new color definition"""
        self.config["colors"][name] = {
            "h": h_range,
            "s": s_range,
            "v": v_range
        }
        return self.save_config()
    
    def update_color(self, name, h_range=None, s_range=None, v_range=None):
        """Update an existing color definition"""
        if name not in self.config["colors"]:
            return False
            
        if h_range is not None:
            self.config["colors"][name]["h"] = h_range
            
        if s_range is not None:
            self.config["colors"][name]["s"] = s_range
            
        if v_range is not None:
            self.config["colors"][name]["v"] = v_range
            
        return self.save_config()
    
    def delete_color(self, name):
        """Delete a color definition"""
        if name in self.config["colors"]:
            del self.config["colors"][name]
            return self.save_config()
        return False
    
    def update_model_config(self, path=None, confidence=None):
        """Update model configuration"""
        if path is not None:
            self.config["model"]["path"] = path
            
        if confidence is not None:
            self.config["model"]["confidence"] = confidence
            
        return self.save_config()
    
    def update_camera_config(self, capture_shape=None, resize_shape=None, transform=None):
        """Update camera configuration"""
        if capture_shape is not None:
            self.config["camera"]["capture_shape"] = capture_shape
            
        if resize_shape is not None:
            self.config["camera"]["resize_shape"] = resize_shape
            
        if transform is not None:
            self.config["camera"]["transform"] = transform
            
        return self.save_config()
    
    def update_barcode_config(self, length=None, max_rotation_angle=None, rotation_step=None):
        """Update barcode configuration"""
        if length is not None:
            self.config["barcode"]["length"] = length
            
        if max_rotation_angle is not None:
            self.config["barcode"]["max_rotation_angle"] = max_rotation_angle
            
        if rotation_step is not None:
            self.config["barcode"]["rotation_step"] = rotation_step
            
        return self.save_config()
    
    def update_database_config(self, path=None, auto_backup=None, backup_interval_days=None):
        """Update database configuration"""
        if path is not None:
            self.config["database"]["path"] = path
            
        if auto_backup is not None:
            self.config["database"]["auto_backup"] = auto_backup
            
        if backup_interval_days is not None:
            self.config["database"]["backup_interval_days"] = backup_interval_days
            
        return self.save_config()
        
    def update_api_config(self, enabled=None, api_url=None, auth_endpoint=None, 
                          project_endpoint=None, username=None, password=None, 
                          cache_duration=None, report_results=None):
        """Update API configuration"""
        if "api" not in self.config:
            self.config["api"] = {
                "enabled": False,
                "api_url": "https://api.example.com",
                "auth_endpoint": "/auth",
                "project_endpoint": "/projects/barcode",
                "username": "",
                "password": "",
                "token_cache_file": "data/token_cache.json",
                "project_cache_file": "data/project_cache.json",
                "project_cache_duration": 24,
                "report_results": False

            }
            
        if enabled is not None:
            self.config["api"]["enabled"] = enabled
            
        if api_url is not None:
            self.config["api"]["api_url"] = api_url
            
        if auth_endpoint is not None:
            self.config["api"]["auth_endpoint"] = auth_endpoint
            
        if project_endpoint is not None:
            self.config["api"]["project_endpoint"] = project_endpoint
            
        if username is not None:
            self.config["api"]["username"] = username
            
        if password is not None:
            self.config["api"]["password"] = password
            
        if cache_duration is not None:
            self.config["api"]["project_cache_duration"] = cache_duration
                
        if report_results is not None:
            self.config["api"]["report_results"] = report_results

        result = self.save_config()
        
        # Clean any prefix_patterns from API mappings
        # self.clean_api_mappings()

        # Reinitialize API client if settings changed
        if result and self.config["api"]["enabled"]:
            self.api_client = APIClient(self.config["api"])
        elif result and not self.config["api"]["enabled"]:
            self.api_client = None
            
        return result
    
    def add_barcode_mapping(self, barcode_prefix, project_name):
        """Add a mapping from barcode prefix to project name"""
        if "unknown_barcode_handling" not in self.config:
            self.config["unknown_barcode_handling"] = {}
            
        self.config["unknown_barcode_handling"][barcode_prefix] = project_name
        return self.save_config()
    
    def delete_barcode_mapping(self, barcode_prefix):
        """Delete a barcode prefix mapping"""
        if "unknown_barcode_handling" in self.config and barcode_prefix in self.config["unknown_barcode_handling"]:
            del self.config["unknown_barcode_handling"][barcode_prefix]
            return self.save_config()
        return False
    
    def get_all_projects(self):
        """Get all project configurations"""
        return self.config["projects"]
    
    def get_all_colors(self):
        """Get all color definitions"""
        return self.config["colors"]
    
    def get_all_barcode_mappings(self):
        """Get all barcode prefix mappings"""
        return self.config.get("unknown_barcode_handling", {})
    
    def clear_api_cache(self):
        """Clear API cache"""
        if self.api_client:
            self.api_client.clear_caches()
            self.logger.info("API cache cleared")
            return True
        return False
    
    def get_all_models(self):
        """
        Get all model configurations
        
        Returns:
            dict: All model configurations
        """
        return self.config.get("models", {})
    
    def add_model(self, name, path, confidence=None):
        """
        Add a model entry into 'models' (non-breaking).
        If confidence omitted, fallback to global model confidence.
        """
        if "models" not in self.config:
            self.config["models"] = {}
        if confidence is None:
            confidence = self.config.get("model", {}).get("confidence", 0.5)
        self.config["models"][name] = {
            "path": path,
            "confidence": confidence
        }
        return self.save_config()

    def update_named_model(self, name, path=None, confidence=None):
        """
        Update an existing named model. Returns False if not found.
        """
        models = self.config.get("models")
        if not models or name not in models:
            return False
        if path is not None:
            models[name]["path"] = path
        if confidence is not None:
            models[name]["confidence"] = confidence
        return self.save_config()

    def delete_model(self, name):
        """
        Delete a named model. Does nothing if models section missing.
        """
        models = self.config.get("models")
        if not models or name not in models:
            return False
        del models[name]
        return self.save_config()

    def get_model_for_project(self, project_name):
        """
        If project has 'model_name' or 'model_path', resolve it.
        Order:
          1. project['model_path']
          2. models[ project['model_name'] ]
          3. convention models/<project_name>.pt (if exists)
          4. fallback single self.config['model']
        """
        project = self.config.get("projects", {}).get(project_name, {})
        # explicit path inside project
        explicit_path = project.get("model_path")
        if explicit_path:
            return {"path": explicit_path,
                    "confidence": self.config.get("model", {}).get("confidence", 0.5)}
        # named model
        model_name = project.get("model_name")
        models = self.get_all_models()
        if model_name and model_name in models:
            return models[model_name]
        # filename convention
        candidate = os.path.join("models", f"{project_name}.pt")
        if os.path.exists(candidate):
            return {"path": candidate,
                    "confidence": self.config.get("model", {}).get("confidence", 0.5)}
        # fallback single model structure
        return self.get_model_config()
    
    def get_project_info(self, barcode):
        """
        Get project information from barcode
        Args:
            barcode (str): The scanned barcode
        Returns:
            dict: Project information including project name and config
        """
        try:
            # Try to get project from barcode mapping first
            project, project_config = self.get_project_from_barcode(barcode)
            
            if project and project_config:
                return {
                    'project': project,
                    'barcode': barcode,
                    'customer': project_config.get('customer', 'AXC'),
                    'type': project_config.get('type', 'standard'),
                    'dual_pcb': project_config.get('dual_pcb', False),
                    'dual_serial_support': project_config.get('dual_serial_support', False),
                    'model_name': project_config.get('model_name', project),
                    **project_config  # Include all project config
                }
            else:
                # Default project info if no specific project found
                return {
                    'project': 'Default_Project',
                    'barcode': barcode,
                    'customer': 'AXC',
                    'type': 'standard',
                    'dual_pcb': False,
                    'dual_serial_support': False,
                    'model_name': 'default'
                }
                
        except Exception as e:
            self.logger.error(f"Error getting project info for barcode {barcode}: {e}")
            return {
                'project': None,
                'barcode': barcode,
                'customer': 'AXC',
                'type': 'standard',
                'dual_pcb': False,
                'dual_serial_support': False,
                'model_name': 'default'
            }
        
    def migrate_single_pcb_projects_to_dual_structure(self):
        """Migrate existing single PCB projects to use dual_pcb=true structure"""
        try:
            projects = self.get_all_projects()
            updated_projects = []
            
            for project_name, project_config in projects.items():
                pcb1_enabled = project_config.get('pcb1_enabled', True)
                pcb2_enabled = project_config.get('pcb2_enabled', True)
                dual_pcb = project_config.get('dual_pcb', False)
                dual_serial = project_config.get('dual_serial_support', False)
                
                # Check if this is a single PCB project that needs migration
                if (pcb1_enabled and not pcb2_enabled) or (not pcb1_enabled and pcb2_enabled):
                    if not dual_pcb:  # Only migrate if not already using dual structure
                        # Update to use dual structure
                        project_config['dual_pcb'] = True
                        project_config['dual_serial_support'] = False
                        
                        # Update the project
                        self.update_project_full(project_name, project_config)
                        updated_projects.append(project_name)
                        
                        self.logger.info(f"Migrated project '{project_name}' to dual PCB structure")
            
            if updated_projects:
                self.logger.info(f"Migration complete: Updated {len(updated_projects)} projects: {updated_projects}")
                return True
            else:
                self.logger.info("No projects needed migration")
                return False
                
        except Exception as e:
            self.logger.error(f"Error during project migration: {e}")
            return False  