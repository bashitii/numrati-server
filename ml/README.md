# Numrati price model

This folder has the trained model that gives the plate prices in the app. The server asks it on port 8000.

## Start it

On a Mac, double-click `Start ML.command`. The first time it installs the libraries, so it takes a few minutes. Or use the terminal:

```bash
cd ml
pip3 install -r requirements-api.txt
python3 -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Keep the window open while you use the app. In the server `.env` file you need `ML_API_URL=http://127.0.0.1:8000`.
To check it, open http://localhost:8000/estimate?plate=10-77777

If the model is not running, the app says the price is not available.

## Files

- `api.py`: the API that the server calls
- `predict.py`: gives the price for one plate
- `plate_rules.py`, `enhance_data.py`, `clean_opensooq.py`: find the features of a number (digits, repeated, sequence...)
- `train_model.py`: how the model was trained and tested
- `models/price_model.joblib`: the trained model (Random Forest)
- `results/`: the report and the charts

## The data

The training files are not here, because part of the prices came from OpenSooq ads and they are not ours to share.
The 484 plates that were seen on OpenSooq were also removed from the list inside the model file. The prices stay the same, only the number of similar plates is a little smaller.
