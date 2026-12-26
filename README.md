# Twiggy Genie

An AI-powered food ordering assistant for restaurant discovery, dietary filtering, cart management and order processing.

## Features
- Restaurant and dish discovery
- Dietary preference and allergen validation
- Jain-friendly food filtering
- Cart management
- Order preview and confirmation
- Order tracking and cancellation
- Bearer-token authentication
- Restaurant availability validation
- Delivery ETA estimation

## Technology Stack
- Python
- FastAPI
- Pydantic
- FastMCP
- SQLite
- Uvicorn

## Dataset
- 120 restaurants across 6 Indian cities
- 3,000 dishes
- Restaurant locations, ratings and availability
- Dish prices, preparation times and dietary information

## Installation
Install dependencies:

pip install fastapi uvicorn pydantic fastmcp

## Run the API

uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload

## API Documentation

Open http://localhost:8001/docs while the API is running.

## Delivery ETA

ETA = Preparation Time + Estimated Travel Time.

Travel time is estimated using Haversine distance and an assumed average speed of 30 km/h. Actual road distance and live traffic are not included.

## Run Evaluation

python3 tests/evaluate.py

## License

No license has been specified yet.
