from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends
from fastapi.middleware.cors import CORSMiddleware
from database import collection
from auth import verify_token
import json

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Store active connections per document
connections = {}

@app.websocket("/ws/{doc_id}")
async def websocket_endpoint(websocket: WebSocket, doc_id: str):
    await websocket.accept()

    if doc_id not in connections:
        connections[doc_id] = []

    connections[doc_id].append(websocket)

    # Send existing content
    document = collection.find_one({"doc_id": doc_id})
    if document:
        await websocket.send_json({
            "type": "content",
            "content": document.get("content", "")
        })

    # Send online users count
    await broadcast_users(doc_id)

    try:
        while True:
            data = await websocket.receive_text()
            data = json.loads(data)

            # ================= CONTENT UPDATE =================
            if data["type"] == "content":

                collection.update_one(
                    {"doc_id": doc_id},
                    {
                        "$set": {"content": data["content"]},
                        "$push": {
                            "versions": {
                                "content": data["content"]
                            }
                        }
                    },
                    upsert=True
                )

                # Broadcast updated content
                for connection in connections[doc_id]:
                    if connection != websocket:
                        await connection.send_json({
                            "type": "content",
                            "content": data["content"]
                        })

            # ================= CURSOR UPDATE =================
            if data["type"] == "cursor":
                for connection in connections[doc_id]:
                    if connection != websocket:
                        await connection.send_json({
                            "type": "cursor",
                            "position": data["position"]
                        })

    except WebSocketDisconnect:
        connections[doc_id].remove(websocket)
        await broadcast_users(doc_id)


# ================= HELPER FUNCTION =================

async def broadcast_users(doc_id):
    if doc_id in connections:
        for connection in connections[doc_id]:
            await connection.send_json({
                "type": "users",
                "count": len(connections[doc_id])
            })
