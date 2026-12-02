import os
import datetime as dt
import requests
import sqlite3
import time
import json
import random

def setup_db():
    conn = sqlite3.connect('kuantip_prods.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS productos_no_sku (
            id INTEGER PRIMARY KEY,
            name TEXT,
            brand_id INTEGER,
            brand_name TEXT,
            is_weight_based INTEGER DEFAULT 0,
            raw_json TEXT
        )
    ''')
    if 'fecha_extraccion' not in {column[1] for column in cursor.execute('PRAGMA table_info(productos_no_sku)')}:
        cursor.execute('ALTER TABLE productos_no_sku ADD COLUMN fecha_extraccion TEXT')
    conn.commit()
    return conn

def scrape_kuantip_api():
    conn = setup_db()
    cursor = conn.cursor()
    
    url = "https://api-staging.kuantip.app/products"
    
    headers = {
        "Accept": "*/*",
        "Authorization": 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpZCI6NiwiY2xpZW50X2lkIjoibWFyY29zLWt1YW50aXAtdXNlciIsImVtYWlsIjoibWFyY29zQGt1YW50aXAuY29tIiwicm9sZSI6Im9wZXJhdG9yIiwicGVybWlzc2lvbnMiOlsiem9uZXMiLCJ0aWNrZXRzIiwiYnJhbmNoZXMiLCJwcm9kdWN0X2NvbGxlY3RvciIsIm1lcmNoYW50Iiwic2t1Il0sImVudGl0eSI6IlVTRVIiLCJzaWQiOiIyYmJkN2VjMC05ODRkLTQ3YzEtYWM4MS02MDFiZjVlOTIwY2UiLCJ0b2tlbl91c2UiOiJhY2Nlc3MiLCJleHAiOjE3OTQ4NzcxNzUsImlhdCI6MTc5NDc5MDc3NSwianRpIjoiNDYyMGM2MGMtNTQzYy00OTQ0LTk1YTItMDY4MGU5YmM5YmU0In0.9BgDKItX7pvMp8uN5kWUXtaF9Z1XZlt9wfu4u4Xku40', 
        "Origin": "https://backoffice-staging.kuantip.app",
        "Referer": "https://backoffice-staging.kuantip.app/",
        "User-Agent": "Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Mobile Safari/537.36",
        "Ngrok-Skip-Browser-Warning": "1"
    }
    
    total_pages = 642
    productos_guardados = 0

    print("Iniciando extracción masiva con tamaño fijo de 100 por página...")

    for page in range(total_pages):
        # Definimos los parámetros limpios en CADA iteración para evitar alteraciones
        params = {
            "size": 100,
            "order_by": "created_at_desc",
            "sku": "false",
            "page": page
        }
        
        response = requests.get(url, headers=headers, params=params)
        
        if response.status_code != 200:
            print(f"Error en página {page}: Status {response.status_code}. Reintentando...")
            time.sleep(1.5)
            response = requests.get(url, headers=headers, params=params)
            if response.status_code != 200:
                print(f"   Fallo persistente en página {page}. Saltando...")
                continue
                
        data = response.json()
        items = data.get("items", [])
        
        print(f"-> Página {page + 1}/{total_pages} | Ítems devueltos por la API: {len(items)}")

        if len(items) == 20:
            print(f"   [ALERTA] La API devolvió solo 20 ítems en la página {page + 1}. URL final llamada: {response.url}")

        for item in items:
            cursor.execute('''
                INSERT OR REPLACE INTO productos_no_sku (id, name, brand_id, brand_name, is_weight_based, raw_json, fecha_extraccion)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                item.get("id"), 
                item.get("name"), 
                item.get("brand_id"), 
                item.get("brand_name"),
                int(item.get("is_weight_based", False)),
                json.dumps(item),
                dt.datetime.now(dt.timezone(dt.timedelta(hours=-4))).isoformat(timespec="seconds"),
            ))
            productos_guardados += 1
            
        conn.commit()
        time.sleep(random.uniform(0.1, 0.3))
        
    conn.close()
    print(f"¡Proceso finalizado! Total de registros almacenados: {productos_guardados}.")

if __name__ == "__main__":
    scrape_kuantip_api()
