#!/usr/bin/env python3
"""
Test script for the API client implementation.
This can be used to verify API integration is working correctly.
"""

import os
import sys
import json
import argparse
import logging
from pathlib import Path

# Set up path to find modules
script_dir = os.path.dirname(os.path.abspath(__file__))
src_dir = os.path.join(script_dir, 'src')
if src_dir not in sys.path:
    sys.path.append(src_dir)

# Import API client
from api_client import APIClient

def setup_logging():
    """Set up logging configuration"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )
    return logging.getLogger('api_test')

def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(description='Test API client integration')
    
    parser.add_argument('-c', '--config', type=str, default='config/config.json',
                       help='Path to configuration file')
    parser.add_argument('-b', '--barcode', type=str, required=True,
                       help='Barcode to test lookup with')
    parser.add_argument('--clear-cache', action='store_true',
                       help='Clear API cache before test')
    
    return parser.parse_args()

def load_config(config_path):
    """Load configuration from file"""
    try:
        with open(config_path, 'r') as f:
            config = json.load(f)
            return config
    except Exception as e:
        print(f"Error loading configuration: {e}")
        return None

def test_authentication(api_client, logger):
    """Test API authentication"""
    logger.info("Testing API authentication...")
    
    success = api_client._authenticate()
    
    if success:
        logger.info("✅ Authentication successful")
        logger.info(f"Token: {api_client}")
        logger.info(f"Token: {api_client.token}")
        # logger.info(f"Token: {api_client.token[:10]}...{api_client.token[-10:] if len(api_client.token) > 20 else api_client.token}")
        logger.info(f"Token expiry: {api_client.token_expiry}")
        return True
    else:
        logger.error("❌ Authentication failed")
        return False

def test_project_lookup(api_client, barcode, logger):
    """Test project lookup by barcode"""
    logger.info(f"Testing project lookup for barcode: {barcode}")
    
    project_name, project_config = api_client.get_project_by_barcode(barcode)
    
    if project_name:
        logger.info(f"✅ Project found: {project_name}")
        logger.info(f"Project configuration: {json.dumps(project_config, indent=2)}")
        
        # Check cache
        if barcode in api_client.project_cache:
            cache_entry = api_client.project_cache[barcode]
            logger.info(f"Cache entry timestamp: {cache_entry.get('timestamp')}")
            
            # Display original API data if available
            if 'api_data' in cache_entry:
                logger.info(f"Original API data: {json.dumps(cache_entry['api_data'], indent=2)}")
                
        return True
    else:
        logger.error(f"❌ No project found for barcode: {barcode}")
        
        # Check if "not found" is cached
        if barcode in api_client.project_cache and api_client.project_cache[barcode].get('not_found'):
            logger.info("Barcode was cached as 'not found'")
            
        return False

def main():
    """Main function"""
    logger = setup_logging()
    args = parse_arguments()
    
    # Load configuration
    config = load_config(args.config)
    if not config:
        logger.error("Failed to load configuration")
        return
    
    # Check if API is enabled
    api_config = config.get('api', {})
    if not api_config.get('enabled', False):
        logger.error("API integration is not enabled in configuration")
        logger.info("Update your config file to enable API integration:")
        logger.info('  "api": { "enabled": true, ... }')
        return
    
    # Create API client
    logger.info("Creating API client...")
    api_client = APIClient(api_config)
    
    # Clear cache if requested
    if args.clear_cache:
        logger.info("Clearing API cache...")
        api_client.clear_caches()
    
    # Test authentication
    auth_success = test_authentication(api_client, logger)
    if not auth_success:
        return
    
    # Test project lookup
    test_project_lookup(api_client, args.barcode, logger)
    
    logger.info("Test completed")

if __name__ == "__main__":
    main()