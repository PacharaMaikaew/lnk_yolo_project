#src/gpio_handler.py
import threading
import time
import logging
from functools import partial

# Conditional import for lgpio (Raspberry Pi 5)
try:
    import lgpio
    LGPIO_AVAILABLE = True
except ImportError:
    LGPIO_AVAILABLE = False
    print("Warning: lgpio module not available. GPIO functionality will be disabled.")

class GPIOHandler:
    """
    Handles GPIO operations for hardware triggers using lgpio for Raspberry Pi 5
    """
    
    def __init__(self, callback=None, debug=False):
        """
        Initialize GPIO handler
        
        Args:
            callback: Function to call when trigger pin is activated
            debug: Enable debug mode for testing without hardware
        """
        self.logger = logging.getLogger('inspection_system.gpio_handler')
        self.callback = callback
        self.debug_mode = debug
        self.running = False
        self.thread = None
        
        # Default pin configuration
        self.trigger_pin = 26  # GPIO pin for trigger input
        self.status_pins = {
            'ready': 22,       # System ready indicator
            'pass': 23,        # Inspection pass indicator
            'fail': 24,        # Inspection fail indicator
            'busy': 25         # System busy indicator
        }
        
        # GPIO handle for lgpio
        self.h = None
        
        # Check for lgpio availability
        if not LGPIO_AVAILABLE and not self.debug_mode:
            self.logger.warning("lgpio module not available. GPIO functionality disabled.")
        
    def initialize(self):
        """Initialize GPIO pins"""
        if self.debug_mode:
            self.logger.info("Debug mode: GPIO simulation enabled")
            return True
            
        if not LGPIO_AVAILABLE:
            self.logger.error("lgpio module not available. Cannot initialize GPIO.")
            return False
            
        try:
            # Create a handle
            self.h = lgpio.gpiochip_open(4)  # Open GPIO chip 4
            
            # Configure input pins with pull-down
            lgpio.gpio_claim_input(self.h, self.trigger_pin, lgpio.SET_PULL_DOWN)
            
            # Configure output pins
            # for pin in self.status_pins.values():
            #     lgpio.gpio_claim_output(self.h, pin, 0)  # Initialize to LOW
            
            # Set ready pin high to indicate system is ready
            # lgpio.gpio_write(self.h, self.status_pins['ready'], 1)
            
            self.logger.info("GPIO initialized successfully")
            return True
            
        except Exception as e:
            self.logger.error(f"Error initializing GPIO: {e}")
            if self.h is not None:
                lgpio.gpiochip_close(self.h)
                self.h = None
            return False
    
    def start_monitoring(self):
        """Start monitoring GPIO inputs in a separate thread"""
        if self.thread is not None and self.running:
            self.logger.warning("GPIO monitoring thread already running")
            return
            
        self.running = True
        self.thread = threading.Thread(target=self._monitor_gpio, daemon=True)
        self.thread.start()
        self.logger.info("GPIO monitoring started")
    
    def stop_monitoring(self):
        """Stop monitoring GPIO inputs"""
        self.running = False
        if self.thread is not None:
            self.thread.join(timeout=1.0)
            self.thread = None
        self.logger.info("GPIO monitoring stopped")
    
    def _monitor_gpio(self):
        """Background thread to monitor GPIO input pins"""
        last_state = 0  # Default state (not triggered)
        debounce_time = 0.5  # 500ms debounce time
        try:
            while self.running:
                if self.debug_mode:
                    # In debug mode, just sleep and continue
                    time.sleep(0.1)
                    continue
                # Read trigger pin
                current_state = lgpio.gpio_read(self.h, self.trigger_pin)
                # Detect rising edge (0 -> 1, active HIGH)
                if last_state == 0 and current_state == 1:
                    # Set busy state
                    # lgpio.gpio_write(self.h, self.status_pins['busy'], 1)
                    
                    # Execute callback if defined
                    if self.callback:
                        self.logger.info("Trigger detected, executing callback")
                        self.callback()
                    
                    # Reset busy state after a short delay
                    # time.sleep(0.1)
                    # lgpio.gpio_write(self.h, self.status_pins['busy'], 0)
                    
                    # Debounce
                    time.sleep(debounce_time)

                # Update last state
                last_state = current_state
                
                # Sleep briefly to avoid high CPU usage
                time.sleep(0.01)
                
        except Exception as e:
            self.logger.error(f"Error in GPIO monitoring thread: {e}")
            self.running = False
    
    def set_status(self, status, value=True):
        """
        Set status indicator pins
        
        Args:
            status: Status indicator to set ('ready', 'pass', 'fail', 'busy')
            value: True to turn on, False to turn off
        """
        if self.debug_mode:
            self.logger.debug(f"Debug mode: Setting {status} to {value}")
            return
            
        if not LGPIO_AVAILABLE or self.h is None:
            return
            
        try:
            if status in self.status_pins:
                pin = self.status_pins[status]
                lgpio.gpio_write(self.h, pin, 1 if value else 0)
        except Exception as e:
            self.logger.error(f"Error setting GPIO status: {e}")
    
    def signal_pass(self, duration=1.0):
        """Signal a pass result for the specified duration"""
        if self.debug_mode:
            self.logger.debug(f"Debug mode: Signaling PASS for {duration}s")
            return
            
        if not LGPIO_AVAILABLE or self.h is None:
            return
            
        try:
            # Turn on pass indicator
            lgpio.gpio_write(self.h, self.status_pins['pass'], 1)
            
            # Create a timer to turn it off after the duration
            timer = threading.Timer(duration, 
                                   partial(lgpio.gpio_write, self.h, self.status_pins['pass'], 0))
            timer.daemon = True
            timer.start()
            
        except Exception as e:
            self.logger.error(f"Error signaling pass: {e}")
    
    def signal_fail(self, duration=1.0):
        """Signal a fail result for the specified duration"""
        if self.debug_mode:
            self.logger.debug(f"Debug mode: Signaling FAIL for {duration}s")
            return
            
        if not LGPIO_AVAILABLE or self.h is None:
            return
            
        try:
            # Turn on fail indicator
            lgpio.gpio_write(self.h, self.status_pins['fail'], 1)
            
            # Create a timer to turn it off after the duration
            timer = threading.Timer(duration, 
                                   partial(lgpio.gpio_write, self.h, self.status_pins['fail'], 0))
            timer.daemon = True
            timer.start()
            
        except Exception as e:
            self.logger.error(f"Error signaling fail: {e}")
    
    def cleanup(self):
        """Release GPIO resources"""
        self.stop_monitoring()
        
        if self.debug_mode:
            self.logger.debug("Debug mode: GPIO cleanup simulation")
            return
            
        if not LGPIO_AVAILABLE or self.h is None:
            return
            
        try:
            # Turn off all outputs
            for pin in self.status_pins.values():
                lgpio.gpio_write(self.h, pin, 0)
            
            # Close GPIO chip
            lgpio.gpiochip_close(self.h)
            self.h = None
            
            self.logger.info("GPIO resources released")
            
        except Exception as e:
            self.logger.error(f"Error cleaning up GPIO: {e}")


if __name__ == "__main__":
    # Test code
    logging.basicConfig(level=logging.DEBUG)
    
    def trigger_callback():
        print("Trigger detected!")
    
    # Use debug mode for testing without hardware
    gpio = GPIOHandler(callback=trigger_callback, debug=False)
    gpio.initialize()
    
    try:
        gpio.start_monitoring()
        print("Monitoring started (debug mode). Press Ctrl+C to exit.")
        
        # Simulate some status changes
        # time.sleep(1)
        # gpio.set_status('busy', True)
        # time.sleep(1)
        # gpio.set_status('busy', False)
        # time.sleep(1)
        # gpio.signal_pass()
        # time.sleep(2)
        # gpio.signal_fail()
        
        # Keep running until interrupted
        while True:
            time.sleep(0.1)
            
    except KeyboardInterrupt:
        print("Exiting...")
    finally:
        gpio.cleanup()