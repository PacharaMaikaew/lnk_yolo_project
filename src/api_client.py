#src/api_client.py
import requests
import json
import time
import os
import logging
from datetime import datetime, timedelta

class APIClient:
    """Client for interacting with the project configuration API"""
    
    def __init__(self, config):
        """
        Initialize API client
        
        Args:
            config: Dictionary containing API configuration
                - api_url: Base URL for the API
                - auth_endpoint: Authentication endpoint
                - project_endpoint: Project lookup endpoint
                - username: API username
                - password: API password
                - token_cache_file: Path to cache the token
                - project_cache_file: Path to cache project data
                - project_cache_duration: How long to cache project data (hours)
                - project_mappings: Optional mapping of API fields to project config
        """
        self.logger = logging.getLogger('inspection_system.api_client')
        
        # API configuration
        self.config = config
        self.base_url = config.get('api_url', 'http://api.example.com')
        self.auth_endpoint = config.get('auth_endpoint', '/auth')
        self.project_endpoint = config.get('project_endpoint', '/projects/barcode')
        self.result_endpoint = config.get('result_endpoint', '/inspection/result')
        
        # Authentication details
        self.username = config.get('username', '')
        self.password = config.get('password', '')
        
        # Token management
        self.token = None
        self.token_expiry = None
        self.token_cache_file = config.get('token_cache_file', 'data/token_cache.json')
        
        # Project cache
        self.project_cache = {}
        self.project_cache_file = config.get('project_cache_file', 'data/project_cache.json')
        self.project_cache_duration = timedelta(hours=config.get('project_cache_duration', 24))

        self.report_results = config.get('report_results', False)

        # Project field mappings (from API response to internal config)
        self.project_mappings = config.get('project_mappings', {})
        
        # Ensure cache directories exist
        os.makedirs(os.path.dirname(self.token_cache_file), exist_ok=True)
        os.makedirs(os.path.dirname(self.project_cache_file), exist_ok=True)
        
        # Load cached data
        self._load_token_cache()
        self._load_project_cache()
    
    def _load_token_cache(self):
        """Load authentication token from cache file"""
        try:
            if os.path.exists(self.token_cache_file):
                with open(self.token_cache_file, 'r') as f:
                    cache = json.load(f)
                    self.token = cache.get('token')
                    
                    # Convert ISO timestamp to datetime
                    expiry_str = cache.get('expiry')
                    if expiry_str:
                        self.token_expiry = datetime.fromisoformat(expiry_str)
                        
                        # If token is expired, clear it
                        if datetime.now() >= self.token_expiry:
                            self.token = None
                            self.token_expiry = None
                            self.logger.info("Cached token has expired")
        except Exception as e:
            self.logger.error(f"Error loading token cache: {e}")
            self.token = None
            self.token_expiry = None
    
    def _save_token_cache(self):
        """Save authentication token to cache file"""
        try:
            cache = {
                'token': self.token,
                'expiry': self.token_expiry.isoformat() if self.token_expiry else None
            }
            
            with open(self.token_cache_file, 'w') as f:
                json.dump(cache, f)
        except Exception as e:
            self.logger.error(f"Error saving token cache: {e}")
    
    def _load_project_cache(self):
        """Load project data from cache file"""
        try:
            if os.path.exists(self.project_cache_file):
                with open(self.project_cache_file, 'r') as f:
                    cache = json.load(f)
                    
                    # Convert timestamps back to datetime
                    for barcode, data in cache.items():
                        if 'timestamp' in data:
                            data['timestamp'] = datetime.fromisoformat(data['timestamp'])
                    
                    self.project_cache = cache
        except Exception as e:
            self.logger.error(f"Error loading project cache: {e}")
            self.project_cache = {}
    
    def _save_project_cache(self):
        """Save project data to cache file"""
        try:
            # Convert datetime to ISO format string for serialization
            cache_copy = {}
            for barcode, data in self.project_cache.items():
                cache_copy[barcode] = data.copy()
                if 'timestamp' in cache_copy[barcode]:
                    cache_copy[barcode]['timestamp'] = data['timestamp'].isoformat()
            
            with open(self.project_cache_file, 'w') as f:
                json.dump(cache_copy, f)
        except Exception as e:
            self.logger.error(f"Error saving project cache: {e}")
    
    def _authenticate(self):
        """
        Authenticate with the API and get access token
        
        Returns:
            Boolean indicating success
        """
        # If we already have a valid token, use it
        if self.token and self.token_expiry and datetime.now() < self.token_expiry:
            return True
        
        try:
            # Make authentication request
            url = f"{self.base_url}{self.auth_endpoint}"
            payload = {
                'username': self.username,
                'password': self.password
            }
            
            response = requests.post(url, json=payload, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                self.token = data.get('access')
                
                # Calculate token expiry (default to 24 hours if not provided)
                expires_in = data.get('expires_in', 86400)  # 24 hours in seconds
                self.token_expiry = datetime.now() + timedelta(seconds=expires_in)
                
                # Save to cache
                self._save_token_cache()
                
                self.logger.info("Successfully authenticated with API")
                return True
            else:
                self.logger.error(f"Authentication failed: {response.status_code} - {response.text}")
                return False
                
        except Exception as e:
            self.logger.error(f"Error during authentication: {e}")
            return False
    
    def _map_api_response_to_project_config(self, api_data):
        """
        Map API response data to project configuration format
        
        Args:
            api_data: Data from API response
            
        Returns:
            Tuple of (project_name, project_config)
        """
        # Default configuration
        default_config = {
            "color": None,
            "label_count": 2,
            "spacer_count": 3
        }
        
        # If no data, return defaults
        if not api_data:
            return None, default_config
        
        # Get the most recent/relevant entry if multiple entries exist
        # In this case, we'll use the last entry as it's likely the most current
        project_entry = api_data[-1] if isinstance(api_data, list) and api_data else api_data
        
        # Extract project name from the API response
        # We'll use meta_project as the primary project identifier
        project_name = project_entry.get('svi_project', None)
        if '908-' not in project_name:
            project_name = api_data[0].get('svi_project', None) if isinstance(api_data, list) else project_name
        if not project_name:
            # Fallback to customer_project if meta_project is not available
            project_name = project_entry.get('customer_project', None)
            
        project_suffix = project_name.split('-')[1]
        # If we still don't have a project name, use a default
        if not project_name or project_name.lower() == 'n/a':
            return None, default_config
        # Look up project name in our project mappings if available
        # This allows us to map API project names to internal project names
        if self.project_mappings and project_suffix in self.project_mappings:
            mapped_config = self.project_mappings.get(project_suffix, {})
            if mapped_config:
                return project_name, mapped_config
        
        # If we don't have specific mapping, create a basic configuration
        # based on common defaults for the detected project type
        
        # Create basic configuration based on project type
        project_config = default_config.copy()
        
        return project_name, project_config
    
    def get_project_by_barcode(self, barcode):
        """
        Get project configuration by barcode
        
        Args:
            barcode: Barcode string
            
        Returns:
            Tuple of (project_name, project_config) or (None, default_config)
        """
        # Check cache first
        if barcode in self.project_cache:
            cached_data = self.project_cache[barcode]
            cache_time = cached_data.get('timestamp')
            
            # If cache is still valid
            if cache_time and datetime.now() - cache_time < self.project_cache_duration:
                self.logger.debug(f"Using cached project data for barcode {barcode}")
                return cached_data.get('project_name'), cached_data.get('project_config')
        
        # Default configuration for API failures
        default_config = {
            "color": None,
            "label_count": 2,
            "spacer_count": 3
        }
        
        # If no barcode provided, return default
        if not barcode:
            return None, default_config
        
        # Ensure we have a valid token
        if not self._authenticate():
            self.logger.error("Failed to authenticate with API")
            return None, default_config
        
        try:
            # Make API request to get project data
            url = f"{self.base_url}{self.project_endpoint}"
            headers = {
                'Authorization': f'Bearer {self.token}',
                'Content-Type': 'application/json'
            }
            
            # Create request payload with SN (serial number/barcode)
            payload = {'sn': barcode}
            
            # Use GET request with body payload as per API requirements
            # Using the 'json' parameter adds the JSON payload to the request body
            response = requests.get(url, headers=headers, json=payload, timeout=10)
            if response.status_code == 200:
                # Parse response
                response_data = response.json()
                # Check if data is available in response
                if 'data' in response_data and response_data['data']:
                    api_data = response_data['data']
                    
                    # Map API response to project configuration
                    project_name, project_config = self._map_api_response_to_project_config(api_data)
                    print(project_name, project_config)
                    # Cache the result
                    self.project_cache[barcode] = {
                        'project_name': project_name,
                        'project_config': project_config,
                        'timestamp': datetime.now(),
                        'api_data': api_data  # Store original API data for reference
                    }
                    self._save_project_cache()
                    
                    if project_name:
                        self.logger.info(f"Retrieved project data for barcode {barcode}: {project_name}")
                        return project_name, project_config
                    else:
                        self.logger.warning(f"No valid project name found in API response for barcode {barcode}")
                        return None, default_config
                        
                elif 'message' in response_data and response_data['message'] == 'Serial Number not found':
                    self.logger.warning(f"Barcode {barcode} not found in API")
                    
                    # Cache negative result to avoid repeated lookups
                    self.project_cache[barcode] = {
                        'project_name': None,
                        'project_config': default_config,
                        'timestamp': datetime.now(),
                        'not_found': True
                    }
                    self._save_project_cache()
                    
                    return None, default_config
                else:
                    self.logger.error(f"Unexpected API response format: {response_data}")
                    return None, default_config
            
            elif response.status_code == 401:
                # Token may have expired - clear it and try again
                self.logger.warning("Authentication token rejected, attempting to re-authenticate")
                self.token = None
                self.token_expiry = None
                
                # Try once more with fresh authentication
                if self._authenticate():
                    return self.get_project_by_barcode(barcode)
                else:
                    return None, default_config
            
            elif response.status_code == 404:
                # Barcode not found
                self.logger.warning(f"Barcode {barcode} not found in API (404 response)")
                
                # Cache negative result to avoid repeated lookups
                self.project_cache[barcode] = {
                    'project_name': None,
                    'project_config': default_config,
                    'timestamp': datetime.now(),
                    'not_found': True
                }
                self._save_project_cache()
                
                return None, default_config
            
            else:
                self.logger.error(f"API request failed: {response.status_code} - {response.text}")
                return None, default_config
                
        except Exception as e:
            self.logger.error(f"Error getting project data: {e}")
            return None, default_config
    
    def clear_caches(self):
        """Clear all cached data"""
        self.token = None
        self.token_expiry = None
        self.project_cache = {}
        
        # Remove cache files
        try:
            if os.path.exists(self.token_cache_file):
                os.remove(self.token_cache_file)
                
            if os.path.exists(self.project_cache_file):
                os.remove(self.project_cache_file)
                
            self.logger.info("API caches cleared")
        except Exception as e:
            self.logger.error(f"Error clearing cache files: {e}")
    
    def add_project_mapping(self, api_project_name, internal_config):
        """
        Add a mapping from API project name to internal configuration
        
        Args:
            api_project_name: Name returned by the API (e.g. 'LDL01E-221735LF')
            internal_config: Project configuration dictionary
            
        Returns:
            Boolean indicating success
        """
        if 'project_mappings' not in self.config:
            self.config['project_mappings'] = {}
            
        self.config['project_mappings'][api_project_name] = internal_config
        self.project_mappings = self.config['project_mappings']
        
        return True
    
    def update_inspection_result(self, serial_number, passed, station_id="VISION_INSPECTION"):
        """
        Send inspection result to the API
        
        Args:
            serial_number: The serial number/barcode of the inspected item
            passed: Boolean indicating whether the inspection passed
            station_id: Identifier for the inspection station (default: VISION_INSPECTION)
            
        Returns:
            Boolean indicating success
        """
        # Skip if reporting is disabled
        if not self.report_results:
            self.logger.debug("Inspection result reporting is disabled")
            return True

        # Ensure we have a valid token
        if not self._authenticate():
            self.logger.error("Failed to authenticate with API when sending inspection result")
            return False
        
        try:
            # Create the endpoint URL using configured result endpoint
            url = f"{self.base_url}{self.result_endpoint}"
            
            # Set up headers with authentication
            headers = {
                'Authorization': f'Bearer {self.token}',
                'Content-Type': 'application/json'
            }
            
            # Create payload
            payload = {
                'serial_number': serial_number,
                'station_id': station_id,
                'passed': passed,
                'timestamp': datetime.now().isoformat(),
                'additional_data': {
                    'system': 'Vision Inspection System',
                    'version': '1.0'
                }
            }
            
            # Send the request
            response = requests.post(url, json=payload, headers=headers, timeout=10)
            
            # Check response
            if response.status_code in [200, 201, 204]:
                self.logger.info(f"Successfully reported inspection result for {serial_number}")
                return True
            elif response.status_code == 401:
                # Token may have expired - clear it and try again
                self.logger.warning("Authentication token rejected when sending inspection result, attempting to re-authenticate")
                self.token = None
                self.token_expiry = None
                
                # Try once more with fresh authentication
                if self._authenticate():
                    return self.update_inspection_result(serial_number, passed, station_id)
                else:
                    return False
            else:
                self.logger.error(f"Failed to report inspection result: {response.status_code} - {response.text}")
                return False
                
        except Exception as e:
            self.logger.error(f"Error reporting inspection result: {e}")
            return False