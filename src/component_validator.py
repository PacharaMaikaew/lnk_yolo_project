# src/component_validator.py
class ComponentValidator:
    """Validates components against project requirements"""
    
    def __init__(self, config_manager):
        """Initialize with configuration manager"""
        self.config_manager = config_manager
        self.class_indices = config_manager.get_class_indices()
    
    def validate_components(self, detected_counts, project_config):
        """
        Validate detected component counts against project requirements
        
        Args:
            detected_counts: Dictionary of detected component counts
            project_config: Project configuration dictionary (from get_project_from_barcode)
            
        Returns:
            Tuple of (is_valid, missing_components, project_color)
        """
        customer = 'AXC'
        project_color = None
        if customer == 'LDL':
            # Use directly provided config values
            project_color = project_config.get("color")
            project_label_count = project_config.get("label_count", 2)
            project_spacer_count = project_config.get("spacer_count", 3)
            
            # Required counts
            required_counts = {
                "spacer": project_spacer_count,
                "label": project_label_count,
                "sticker": 0 if project_color is None else 1
            }
        elif customer == 'AXC':
            
            required_counts = {
                "rubber": 1,
                "triangle": 1,
                "curved": 4,
                "screw": 4,
                "black dome": 1,
                "black rectangle": 1,
                "speaker": 1
            }
        # Check for missing components
        missing_components = []
        for component, required_count in required_counts.items():
            detected_count = detected_counts.get(component, 0)
            if detected_count < required_count:
                missing_components.append(component)
                
        is_valid = len(missing_components) == 0
        return is_valid, missing_components, project_color
    
    def validate_color(self, color_name, project_color):
        """
        Validate detected color against project requirements
        
        Args:
            color_name: Detected color name
            project_color: Required project color
            
        Returns:
            Boolean indicating if color is valid
        """
        if project_color is None:
            # No color requirement
            return True
            
        if color_name is None:
            # Color required but not detected
            return False
            
        return color_name == project_color
    
    def get_validation_message(self, is_valid, missing_components, color_valid, detected_color, project_color):
        """
        Generate validation message for display
        
        Args:
            is_valid: Whether all components are valid
            missing_components: List of missing components
            color_valid: Whether color is valid
            detected_color: Detected color name
            project_color: Required project color
            
        Returns:
            Dictionary with validation messages
        """
        messages = {}
        
        # Components validation message
        if is_valid:
            messages['components'] = {
                'text': 'Components OK',
                'color': (0, 255, 0)  # Green
            }
        else:
            result_text = 'Missing'
            for component in missing_components:
                result_text += f' {component.capitalize()},'
            messages['components'] = {
                'text': result_text[:-1],  # Remove trailing comma
                'color': (0, 0, 255)  # Red
            }
        
        # Color validation message
        if project_color is not None:
            if detected_color is None:
                messages['color'] = {
                    'text': 'Color NG',
                    'color': (0, 0, 255)  # Red
                }
            elif color_valid:
                messages['color'] = {
                    'text': f'Color OK ({project_color})',
                    'color': (0, 255, 0)  # Green
                }
            else:
                messages['color'] = {
                    'text': f'Color NG (Got: {detected_color}, Expected: {project_color})',
                    'color': (0, 0, 255)  # Red
                }
        
        # Overall validation
        overall_valid = is_valid and (color_valid or project_color is None)
        messages['overall'] = {
            'text': 'PASS' if overall_valid else 'FAIL',
            'color': (0, 255, 0) if overall_valid else (0, 0, 255)  # Green or Red
        }
        
        return messages
    
    def check_missing_components(self, detected_counts, project):
        """
        Check which components are missing
        
        Args:
            detected_counts: Dictionary of detected component counts
            project: Project name
            
        Returns:
            Dictionary of {component: {'expected': count, 'actual': count, 'missing': count}}
        """
        if project is not None:
            project_color, project_label_count = self.config_manager.get_project_specs(project)
            project_sticker_count = 0 if project_color is None else 1
        else:
            project_sticker_count = 1
            project_label_count = 2
            project_color = None
            
        # Required counts
        required_counts = {
            "spacer": 3,
            "label": project_label_count,
            "sticker": project_sticker_count
        }
        
        # Check each component
        result = {}
        for component, expected_count in required_counts.items():
            actual_count = detected_counts.get(component, 0)
            missing_count = max(0, expected_count - actual_count)
            
            result[component] = {
                'expected': expected_count,
                'actual': actual_count,
                'missing': missing_count
            }
        
        return result
    
    def get_component_statistics(self, component_counts):
        """
        Calculate component statistics
        
        Args:
            component_counts: Dictionary from check_missing_components
            
        Returns:
            Dictionary with statistics
        """
        total_expected = 0
        total_actual = 0
        total_missing = 0
        
        for component, counts in component_counts.items():
            total_expected += counts['expected']
            total_actual += counts['actual']
            total_missing += counts['missing']
        
        completion_rate = (total_actual / total_expected * 100) if total_expected > 0 else 0
        
        return {
            'total_expected': total_expected,
            'total_actual': total_actual,
            'total_missing': total_missing,
            'completion_rate': completion_rate
        }
