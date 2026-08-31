#!/bin/bash
# Create and set up the project virtual environment
# Run this once after cloning or if you need a fresh venv.

cd "$(dirname "$0")"

echo "Creating virtual environment..."
python3 -m venv venv

source venv/bin/activate

echo "Upgrading pip..."
pip install --upgrade pip

echo "Installing dependencies..."
pip install -r requirements.txt

echo ""
echo "Done! Activate with:  source venv/bin/activate"
echo "Run the app with:    ./run.sh --simulate"
