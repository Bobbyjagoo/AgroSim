# backend/main.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from datetime import datetime, timedelta
import random
import asyncio
import json
import uuid
from typing import List, Dict
from pydantic import BaseModel
import sqlite3
from contextlib import contextmanager

app = FastAPI()

# Mount static files for frontend
app.mount("/static", StaticFiles(directory="static"), name="static")

# Database setup
@contextmanager
def get_db():
    conn = sqlite3.connect('farm.db')
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    with get_db() as conn:
        conn.execute('''
        CREATE TABLE IF NOT EXISTS sensors (
            id TEXT PRIMARY KEY,
            name TEXT,
            field TEXT,
            sensor_type TEXT
        )
        ''')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS readings (
            sensor_id TEXT,
            timestamp DATETIME,
            moisture REAL,
            nutrients REAL,
            battery REAL,
            health REAL,
            FOREIGN KEY(sensor_id) REFERENCES sensors(id)
        )
        ''')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS events (
            id TEXT PRIMARY KEY,
            sensor_id TEXT,
            timestamp DATETIME,
            event_type TEXT,
            details TEXT,
            FOREIGN KEY(sensor_id) REFERENCES sensors(id)
        )
        ''')
        conn.commit()

init_db()

# Models
class SensorConfig(BaseModel):
    name: str
    field: str
    sensor_type: str = "soil"

class SensorReading(BaseModel):
    moisture: float
    nutrients: float
    battery: float
    health: float

class EventLog(BaseModel):
    event_type: str  # "irrigation" or "fertilization"
    details: str

# Simulation Classes
class SoilSensor:
    def __init__(self, config: SensorConfig):
        self.id = str(uuid.uuid4())
        self.name = config.name
        self.field = config.field
        self.sensor_type = config.sensor_type
        self.moisture = random.uniform(30, 70)
        self.nutrients = random.uniform(30, 70)
        self.battery = 100.0
        self.health = random.uniform(50, 90)
        self.moisture_history = []
        self.nutrient_history = []
        self.health_history = []
        self.last_fertilization = None
        self.save_to_db()
    
    def save_to_db(self):
        with get_db() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sensors VALUES (?, ?, ?, ?)",
                (self.id, self.name, self.field, self.sensor_type)
            )
            conn.commit()
    
    def update(self, weather: Dict):
        # Simulate natural changes
        self.battery = max(0, self.battery - 0.1)
        
        # Weather effects
        if weather['condition'] == 'rain':
            self.moisture = min(100, self.moisture + random.uniform(5, 15))
            self.nutrients = max(0, self.nutrients - random.uniform(0.5, 2))  # leaching
        elif weather['condition'] == 'sunny':
            self.moisture = max(0, self.moisture - random.uniform(2, 8))
        
        # Plant health changes based on conditions
        health_change = 0
        if self.moisture < 30:
            health_change -= random.uniform(0.5, 2)
        elif self.moisture > 80:
            health_change -= random.uniform(0.2, 1)
        else:
            health_change += random.uniform(0.1, 0.5)
        
        if self.nutrients < 30:
            health_change -= random.uniform(0.3, 1.5)
        
        self.health = max(0, min(100, self.health + health_change))
        
        # Record history
        timestamp = datetime.now()
        self.moisture_history.append((timestamp, self.moisture))
        self.nutrient_history.append((timestamp, self.nutrients))
        self.health_history.append((timestamp, self.health))
        
        # Save to database
        with get_db() as conn:
            conn.execute(
                "INSERT INTO readings VALUES (?, ?, ?, ?, ?, ?)",
                (self.id, timestamp, self.moisture, self.nutrients, self.battery, self.health)
            )
            conn.commit()
        
        return {
            "id": self.id,
            "timestamp": timestamp.isoformat(),
            "moisture": self.moisture,
            "nutrients": self.nutrients,
            "battery": self.battery,
            "health": self.health
        }
    
    def needs_irrigation(self):
        return self.moisture < 30
    
    def needs_fertilization(self):
        if self.last_fertilization and (datetime.now() - self.last_fertilization) < timedelta(days=3):
            return False
        return self.nutrients < 40 and 30 < self.moisture < 70
    
    def irrigate(self):
        self.moisture = min(100, self.moisture + random.uniform(20, 40))
        event = {
            "id": str(uuid.uuid4()),
            "sensor_id": self.id,
            "timestamp": datetime.now().isoformat(),
            "event_type": "irrigation",
            "details": f"Increased moisture to {self.moisture:.1f}%"
        }
        with get_db() as conn:
            conn.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
                (event["id"], event["sensor_id"], event["timestamp"], event["event_type"], event["details"])
            )
            conn.commit()
        return event
    
    def fertilize(self):
        self.nutrients = min(100, self.nutrients + random.uniform(20, 40))
        self.last_fertilization = datetime.now()
        event = {
            "id": str(uuid.uuid4()),
            "sensor_id": self.id,
            "timestamp": datetime.now().isoformat(),
            "event_type": "fertilization",
            "details": f"Increased nutrients to {self.nutrients:.1f}%"
        }
        with get_db() as conn:
            conn.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
                (event["id"], event["sensor_id"], event["timestamp"], event["event_type"], event["details"])
            )
            conn.commit()
        return event
    
    def predict_yield(self):
        # Simple yield prediction based on average health
        avg_health = sum(h[1] for h in self.health_history[-24:]) / min(24, len(self.health_history))
        return min(100, max(0, (avg_health - 50) * 2))

class WeatherSimulator:
    def __init__(self):
        self.conditions = ['sunny', 'partly cloudy', 'cloudy', 'rain']
        self.current_condition = 'sunny'
        self.temperature = 22.0
        self.humidity = 60.0
    
    def update(self):
        # Random weather changes
        if random.random() < 0.2:
            self.current_condition = random.choice(self.conditions)
        
        # Temperature and humidity adjustments
        if self.current_condition == 'sunny':
            self.temperature += random.uniform(-1, 3)
            self.humidity += random.uniform(-5, -1)
        elif self.current_condition == 'rain':
            self.temperature += random.uniform(-2, 1)
            self.humidity += random.uniform(5, 15)
        else:
            self.temperature += random.uniform(-1, 1)
            self.humidity += random.uniform(-3, 3)
        
        # Clamp values
        self.temperature = max(-5, min(40, self.temperature))
        self.humidity = max(10, min(100, self.humidity))
        
        return {
            "condition": self.current_condition,
            "temperature": self.temperature,
            "humidity": self.humidity,
            "timestamp": datetime.now().isoformat()
        }

class FarmSimulation:
    def __init__(self):
        self.sensors = {}
        self.weather = WeatherSimulator()
        self.is_running = False
        self.simulation_speed = 1  # Real-time by default
    
    def add_sensor(self, config: SensorConfig):
        sensor = SoilSensor(config)
        self.sensors[sensor.id] = sensor
        return sensor
    
    def get_sensor(self, sensor_id: str):
        return self.sensors.get(sensor_id)
    
    def get_all_sensors(self):
        return list(self.sensors.values())
    
    def update(self):
        if not self.is_running:
            return
        
        weather = self.weather.update()
        updates = []
        
        for sensor in self.sensors.values():
            # Update sensor readings
            reading = sensor.update(weather)
            updates.append(reading)
            
            # Autonomous systems
            if sensor.needs_irrigation():
                event = sensor.irrigate()
                updates.append(event)
            
            if sensor.needs_fertilization():
                event = sensor.fertilize()
                updates.append(event)
        
        return updates
    
    async def run_continuous(self, websocket: WebSocket):
        self.is_running = True
        try:
            while self.is_running:
                updates = self.update()
                if updates:
                    await websocket.send_json({
                        "type": "update",
                        "data": updates
                    })
                await asyncio.sleep(1 / self.simulation_speed)
        except WebSocketDisconnect:
            self.is_running = False
        except Exception as e:
            print(f"Simulation error: {e}")
            self.is_running = False

# API Endpoints
@app.get("/", response_class=HTMLResponse)
async def get_dashboard():
    with open("static/index.html") as f:
        return HTMLResponse(content=f.read(), status_code=200)

@app.post("/sensors")
async def create_sensor(config: SensorConfig):
    simulation = app.state.simulation
    sensor = simulation.add_sensor(config)
    return {"id": sensor.id}

@app.get("/sensors")
async def get_sensors():
    simulation = app.state.simulation
    return [{"id": s.id, "name": s.name, "field": s.field} for s in simulation.get_all_sensors()]

@app.get("/sensors/{sensor_id}/readings")
async def get_sensor_readings(sensor_id: str, limit: int = 100):
    with get_db() as conn:
        cursor = conn.execute(
            "SELECT * FROM readings WHERE sensor_id = ? ORDER BY timestamp DESC LIMIT ?",
            (sensor_id, limit)
        )
        return [dict(row) for row in cursor.fetchall()]

@app.get("/sensors/{sensor_id}/events")
async def get_sensor_events(sensor_id: str, limit: int = 20):
    with get_db() as conn:
        cursor = conn.execute(
            "SELECT * FROM events WHERE sensor_id = ? ORDER BY timestamp DESC LIMIT ?",
            (sensor_id, limit)
        )
        return [dict(row) for row in cursor.fetchall()]

@app.get("/weather")
async def get_weather():
    return app.state.simulation.weather.update()

@app.post("/simulation/start")
async def start_simulation():
    app.state.simulation.is_running = True
    return {"status": "running"}

@app.post("/simulation/stop")
async def stop_simulation():
    app.state.simulation.is_running = False
    return {"status": "stopped"}

@app.post("/simulation/speed")
async def set_simulation_speed(speed: float):
    app.state.simulation.simulation_speed = max(0.1, min(10, speed))
    return {"speed": app.state.simulation.simulation_speed}

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("Connected to Smart Farm WebSocket!")
    
    simulation = app.state.simulation

    
    try:
        # Send initial state
        await websocket.send_json({
            "type": "init",
            "sensors": [{"id": s.id, "name": s.name} for s in simulation.get_all_sensors()],
            "weather": simulation.weather.update()
        })
        
        # Start simulation if not running
        if not simulation.is_running:
            simulation.is_running = True
        
        await simulation.run_continuous(websocket)
    except WebSocketDisconnect:
        simulation.is_running = False
    except Exception as e:
        print(f"WebSocket error: {e}")
        simulation.is_running = False

@app.on_event("startup")
async def startup_event():
    app.state.simulation = FarmSimulation()
    # Add some default sensors
    app.state.simulation.add_sensor(SensorConfig(name="North Field", field="Field A"))
    app.state.simulation.add_sensor(SensorConfig(name="South Field", field="Field B"))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)