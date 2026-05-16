import sys
sys.path.insert(0, '.')
from app import translate_text

print('Testing translation...')
try:
    result = translate_text('Hello world', 'hi')
    print('Hindi result:', repr(result))
    
    result2 = translate_text('Hello world', 'ur')
    print('Urdu result:', repr(result2))
    
    result3 = translate_text('Hello world', 'en')
    print('English result:', repr(result3))
except Exception as e:
    print('Error:', e)
    import traceback
    traceback.print_exc()