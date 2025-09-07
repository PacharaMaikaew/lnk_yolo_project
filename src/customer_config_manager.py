# src/customer_config_manager.py
import json
import os
import logging
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List

class CustomerConfigManager:
    """Manages customer-specific configurations"""
    
    def __init__(self, config_dir: str = "config/customers"):
        self.logger = logging.getLogger('inspection_system.customer_config')
        self.config_dir = Path(config_dir)
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.customers = {}
        self.active_customer = None
        self.load_all_customers()
    
    def load_all_customers(self):
        """Load all customer configurations from the config directory"""
        for config_file in self.config_dir.glob("*_config.json"):
            try:
                customer_name = config_file.stem.replace("_config", "")
                with open(config_file, 'r') as f:
                    config = json.load(f)
                    self.customers[customer_name.upper()] = config
                    self.logger.info(f"Loaded customer config: {customer_name}")
            except Exception as e:
                self.logger.error(f"Error loading {config_file}: {e}")
    
    def get_customer_config(self, customer_name: str) -> Optional[Dict[str, Any]]:
        """Get configuration for a specific customer"""
        return self.customers.get(customer_name.upper())
    
    def set_active_customer(self, customer_name: str) -> bool:
        """Set the active customer for the inspection system"""
        if customer_name.upper() in self.customers:
            self.active_customer = customer_name.upper()
            self.logger.info(f"Active customer set to: {customer_name}")
            return True
        self.logger.error(f"Customer {customer_name} not found")
        return False
    
    def get_active_customer_config(self) -> Optional[Dict[str, Any]]:
        """Get the active customer's configuration"""
        if self.active_customer:
            return self.customers.get(self.active_customer)
        return None
    
    def get_component_requirements(self, customer: Optional[str] = None) -> Dict[str, int]:
        """Get component count requirements for a customer"""
        customer = customer or self.active_customer
        config = self.get_customer_config(customer)
        if config and "components" in config:
            return {comp["name"]: comp["required_count"] 
                   for comp in config["components"]}
        return {}
    
    def get_class_indices(self, customer: Optional[str] = None) -> Dict[str, int]:
        """Get YOLO class indices for a customer"""
        customer = customer or self.active_customer
        config = self.get_customer_config(customer)
        if config and "class_indices" in config:
            return config["class_indices"]
        return {}
    
    def get_barcode_type(self, customer: Optional[str] = None) -> str:
        """Get barcode type for a customer (1D or DataMatrix)"""
        customer = customer or self.active_customer
        config = self.get_customer_config(customer)
        if config:
            return config.get("barcode_type", "1D")
        return "1D"
    
    def get_decoder_config(self, customer: Optional[str] = None) -> Dict[str, Any]:
        """Get decoder configuration for a customer"""
        customer = customer or self.active_customer
        config = self.get_customer_config(customer)
        if config and "decoder_config" in config:
            return config["decoder_config"]
        return {}
    
    def create_default_customer_config(self, customer_name: str, barcode_type: str = "1D") -> Dict[str, Any]:
        """Create a default customer configuration template"""
        return {
            "name": customer_name,
            "barcode_type": barcode_type,
            "decoder_config": {
                "timeout_ms": 300 if barcode_type == "DataMatrix" else None,
                "length": 8 if barcode_type == "1D" else None,
                "max_rotation_angle": 25,
                "rotation_step": 1
            },
            "class_indices": {},
            "components": [],
            "projects": {},
            "colors": {},
            "validation_rules": {
                "allow_no_barcode": False,
                "require_color_validation": False
            }
        }
    
    def save_customer_config(self, customer_name: str, config: Dict[str, Any]) -> bool:
        """Save a customer configuration to file"""
        try:
            filepath = self.config_dir / f"{customer_name.lower()}_config.json"
            with open(filepath, 'w') as f:
                json.dump(config, f, indent=4)
            self.customers[customer_name.upper()] = config
            self.logger.info(f"Saved customer config: {customer_name}")
            return True
        except Exception as e:
            self.logger.error(f"Error saving customer config: {e}")
            return False