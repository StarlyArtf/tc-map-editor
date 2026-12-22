"""Observed public 2.1.344 host signatures shared by visual authoring tools."""
from dataclasses import dataclass


@dataclass(frozen=True)
class HostFunction:
    parameters: tuple
    result: str
    arities: tuple = ()


HOST_FUNCTIONS = {
    name: HostFunction((), 'Int') for name in
    ('get_cycle','get_test','get_gate_score','get_delay_score','get_last_time')
}
HOST_FUNCTIONS['get_component_count'] = HostFunction((('kind','ComponentType'),), 'Int', (0,1))
for name in ('ui_set_size','ui_set_width','ui_set_color','ui_set_column_header_size',
             'ui_set_row_header_size','ui_set_address_color','ui_set_instruction_color',
             'ui_set_description_color','ui_set_column_header_color','ui_set_row_header_color'):
    HOST_FUNCTIONS[name] = HostFunction((('id','Str'),('value','Int')), 'None')
HOST_FUNCTIONS.update({
    'ui_set_hidden': HostFunction((('id','Str'),('hidden','Bool')), 'None'),
    'ui_set_position': HostFunction((('id','Str'),('x','Int'),('y','Int')), 'None'),
    'ui_set_text': HostFunction((('id','Str'),('text','Str')), 'None'),
    'ui_set_image_name': HostFunction((('id','Str'),('text','Str')), 'None'),
    'ui_set_instruction': HostFunction((('index','Int'),('code','Int'),('pointer','Int')), 'None'),
    'set_error': HostFunction((('text','Str'),), 'None'),
    'get_event_settings': HostFunction((), 'U16'),
    'add_event': HostFunction((('event_type','U8'),('event_data','U24')), 'None'),
    'add_keyboard_value': HostFunction((('down','Bool'),('key','U8')), 'None'),
    'get_memory': HostFunction((('label','Str'),), 'Int'),
    'get_load_port_input': HostFunction((('label','Str'),), 'Int'),
    'get_screen_connection': HostFunction((('label','Str'),), 'Str'),
    'get_screen_settings': HostFunction((('label','Str'),('index','Int')), 'Int'),
    'get_output': HostFunction((('label','Str'),('index','Int')), 'Int'),
    'get_ram_value': HostFunction((('label','Str'),('address','Int'),('size','Type')), '@Size'),
    'set_ram_value': HostFunction((('label','Str'),('offset','Int'),('value','')), 'None'),
})


def is_ui_target_function(name):
    item = HOST_FUNCTIONS.get(name)
    return bool(name.startswith('ui_set_') and item and item.parameters
                and item.parameters[0][1] == 'Str')
