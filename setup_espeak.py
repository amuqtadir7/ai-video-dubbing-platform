#!/usr/bin/env python3
"""
Setup script to download and install espeak-ng for Windows.
This script downloads espeak-ng, extracts it, and adds it to PATH.
"""

import urllib.request
import zipfile
import os
import sys
import subprocess
from pathlib import Path

def download_file(url, dest_path):
    """Download a file from URL to destination."""
    print(f'Downloading from: {url}')
    try:
        urllib.request.urlretrieve(url, dest_path)
        print(f'Downloaded: {dest_path}')
        return True
    except Exception as e:
        print(f'Download failed: {e}')
        return False

def extract_zip(zip_path, extract_to):
    """Extract ZIP file."""
    print(f'Extracting {zip_path} to {extract_to}...')
    try:
        with zipfile.ZipFile(zip_path, 'r') as z:
            z.extractall(extract_to)
        print(f'Extracted successfully')
        return True
    except Exception as e:
        print(f'Extraction failed: {e}')
        return False

def add_to_path(directory):
    """Add directory to Windows PATH using setx."""
    print(f'Adding {directory} to PATH...')
    try:
        # Use setx to add to user PATH
        cmd = ['setx', 'PATH', f'{directory};%PATH%']
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            print('Successfully added to PATH')
            print('Note: You may need to restart your terminal/VS Code for changes to take effect')
            return True
        else:
            print(f'setx failed: {result.stderr}')
            return False
    except Exception as e:
        print(f'Failed to add to PATH: {e}')
        return False

def verify_espeak(bin_path):
    """Verify espeak-ng is working."""
    import shutil
    espeak_exe = Path(bin_path) / 'espeak-ng.exe'
    
    if not espeak_exe.exists():
        # Try alternate location
        espeak_exe = Path(bin_path) / 'espeak.exe'
    
    if espeak_exe.exists():
        print(f'Found: {espeak_exe}')
        return True
    else:
        print(f'espeak-ng.exe not found in {bin_path}')
        print(f'Contents: {list(Path(bin_path).iterdir())[:10]}')
        return False

def main():
    print('=' * 60)
    print('espeak-ng Setup for Windows')
    print('=' * 60)
    
    # Create installation directory
    install_dir = Path('C:/espeak-ng')
    install_dir.mkdir(exist_ok=True)
    
    print(f'\nInstallation directory: {install_dir}')
    
    # Download espeak-ng (using a direct download from releases or portable version)
    # Try multiple sources for espeak-ng
    urls = [
        # Try older stable releases
        'https://github.com/espeak-ng/espeak-ng/releases/download/1.50.2/espeak-ng-X64.zip',
        'https://github.com/espeak-ng/espeak-ng/releases/download/1.50.0/espeak-ng-X64.zip',
        # Fallback to direct download from a mirror or the main branch
        'https://github.com/espeak-ng/espeak-ng/releases/download/1.51/espeak-ng-X64.zip',
    ]
    
    zip_path = install_dir / 'espeak-ng.zip'
    downloaded = False
    
    for url in urls:
        print(f'\nTrying: {url}')
        if download_file(url, str(zip_path)):
            downloaded = True
            break
    
    if not downloaded:
        print('\nFailed to download from all sources')
        print('Try manual download from: https://github.com/espeak-ng/espeak-ng/releases')
        return False
    
    # Extract
    if not extract_zip(str(zip_path), str(install_dir)):
        return False
    
    # Clean up zip
    try:
        zip_path.unlink()
        print('Cleaned up ZIP file')
    except:
        pass
    
    # Find bin directory
    bin_path = install_dir / 'bin'
    if not bin_path.exists():
        # Check if it extracted directly
        bin_path = install_dir
    
    # Verify
    if not verify_espeak(str(bin_path)):
        print('Warning: Could not verify espeak-ng installation')
    
    # Add to PATH
    if add_to_path(str(bin_path)):
        print('\n' + '=' * 60)
        print('SUCCESS: espeak-ng installed and added to PATH')
        print('=' * 60)
        print('\nIMPORTANT: Restart your terminal or VS Code')
        print('Then run: python -c "import app; print(app.is_espeak_available())"')
        return True
    else:
        print('\nWarning: Could not add to PATH via setx')
        print('You may need to add manually:')
        print(f'  PATH: {bin_path}')
        return False

if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)
