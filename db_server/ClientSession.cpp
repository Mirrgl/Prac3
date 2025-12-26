#include "ClientSession.h"
#include "../common/MessageFraming.h"
#include "Collection.h"
#include <sys/socket.h>
#include <unistd.h>
#include <iostream>
#include <chrono>
#include <cerrno>
#include <cstring>

ClientSession::ClientSession(int clientSocket, DocumentDB& db, DatabaseLockManager& lockManager)
    : clientSocket_(clientSocket)
    , database_(db)
    , lockManager_(lockManager) {
}

ClientSession::~ClientSession() {
    if (clientSocket_ != -1) {
        close(clientSocket_);
    }
}

std::string ClientSession::receiveMessage() {
    char buffer[4096];
    
    while (true) {
        ssize_t bytesRead = recv(clientSocket_, buffer, sizeof(buffer), 0);
        
        if (bytesRead < 0) {
            std::cerr << "Error: Failed to receive data - errno: " << errno 
                      << " (" << strerror(errno) << ")" << std::endl;
            return "";
        }
        
        if (bytesRead == 0) {
            return "";
        }
        
        receiveBuffer_.append(buffer, bytesRead);
        
        if (receiveBuffer_.size() > 10 * 1024 * 1024) {
            std::cerr << "Error: Receive buffer exceeded maximum size (10MB)" << std::endl;
            return "";
        }
        
        if (MessageFraming::hasCompleteMessage(receiveBuffer_)) {
            size_t bytesConsumed = 0;
            std::string message;
            
            try {
                message = MessageFraming::extractMessage(receiveBuffer_, bytesConsumed);
            } catch (const std::exception& e) {
                std::cerr << "Error: Failed to extract message: " << e.what() << std::endl;
                return "";
            }
            
            if (!message.empty()) {
                receiveBuffer_.erase(0, bytesConsumed);
                return message;
            }
        }
    }
}

bool ClientSession::sendMessage(const std::string& message) {
    try {
        std::string framedMessage = MessageFraming::frameMessage(message);
        
        size_t totalSent = 0;
        while (totalSent < framedMessage.size()) {
            ssize_t sent = send(clientSocket_, framedMessage.c_str() + totalSent, framedMessage.size() - totalSent, 0);
            
            if (sent < 0) {
                std::cerr << "Error: Failed to send message - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
                return false;
            }
            
            if (sent == 0) {
                std::cerr << "Error: Connection closed while sending message" << std::endl;
                return false;
            }
            
            totalSent += sent;
        }
        
        return true;
    } catch (const std::exception& e) {
        std::cerr << "Error: Failed to frame message: " << e.what() << std::endl;
        return false;
    }
}

void ClientSession::handleRequests() {
    while (true) {
        std::string message = receiveMessage();
        
        if (message.empty()) {
            std::cout << "Client disconnected" << std::endl;
            break;
        }
        
        try {
            nlohmann::json request = nlohmann::json::parse(message);
            processRequest(request);
        } catch (const nlohmann::json::parse_error& e) {
            std::cerr << "Error: JSON parse error at byte " << e.byte << ": " << e.what() << std::endl;
            std::cerr << "Received message: " << message.substr(0, 200) << (message.size() > 200 ? "..." : "") << std::endl;
            
            nlohmann::json errorResponse = createErrorResponse("Invalid JSON format: " + std::string(e.what()));
            sendMessage(errorResponse.dump());
        } catch (const std::exception& e) {
            std::cerr << "Error: Unexpected exception while processing request: " << e.what() << std::endl;
            nlohmann::json errorResponse = createErrorResponse("Internal server error: " + std::string(e.what()));
            sendMessage(errorResponse.dump());
        }
    }
}

void ClientSession::processRequest(const nlohmann::json& request) {
    // Check if this is a SIEM agent batch message
    if (request.contains("agent_id") && request.contains("events") && request["events"].is_array()) {
        // Handle SIEM agent batch format
        processAgentBatch(request);
        return;
    }
    
    if (!request.contains("database") || !request.contains("operation") || !request.contains("collection")) {
        std::string missingFields;
        if (!request.contains("database")) missingFields += "database ";
        if (!request.contains("operation")) missingFields += "operation ";
        if (!request.contains("collection")) missingFields += "collection ";
        
        nlohmann::json errorResponse = createErrorResponse("Missing required fields: " + missingFields);
        sendMessage(errorResponse.dump());
        return;
    }
    
    if (!request["database"].is_string() || !request["operation"].is_string() || !request["collection"].is_string()) {
        nlohmann::json errorResponse = createErrorResponse("Invalid field types: database, operation, and collection must be strings");
        sendMessage(errorResponse.dump());
        return;
    }
    
    std::string databaseName = request["database"];
    std::string operation = request["operation"];
    std::string collectionName = request["collection"];
    
    if (operation != "insert" && operation != "find" && operation != "delete" && operation != "update") {
        nlohmann::json errorResponse = createErrorResponse("Invalid operation: '" + operation + "'. Supported operations: insert, find, delete, update");
        sendMessage(errorResponse.dump());
        return;
    }
    
    Collection* collection = database_.getCollection(collectionName);
    if (!collection) {
        nlohmann::json errorResponse = createErrorResponse("Collection not found: '" + collectionName + "'. Please check the collection name.");
        sendMessage(errorResponse.dump());
        return;
    }
    
    bool needsLock = (operation == "insert" || operation == "delete" || operation == "update");
    if (needsLock) {
        std::cout << "Acquiring lock for database: " << databaseName << std::endl;
        
        if (!lockManager_.acquireLock(databaseName, std::chrono::milliseconds(10000))) {
            std::cerr << "Error: Failed to acquire database lock for '" << databaseName << "' within timeout period (10 seconds)" << std::endl;
            nlohmann::json errorResponse = createErrorResponse("Failed to acquire database lock (timeout after 10 seconds). Database may be busy.");
            sendMessage(errorResponse.dump());
            return;
        }
        
        std::cout << "Lock acquired for database: " << databaseName << std::endl;
    }
    
    try {
        if (operation == "insert") {
            if (!request.contains("data") || !request["data"].is_array()) {
                nlohmann::json errorResponse = createErrorResponse("Insert operation requires 'data' field containing an array of documents");
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(errorResponse.dump());
                return;
            }
            
            nlohmann::json dataArray = request["data"];
            
            if (dataArray.empty()) {
                nlohmann::json errorResponse = createErrorResponse("Insert operation requires at least one document in 'data' array");
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(errorResponse.dump());
                return;
            }
            
            int insertedCount = 0;
            
            for (const auto& doc : dataArray) {
                if (!doc.is_object()) {
                    nlohmann::json errorResponse = createErrorResponse("Each document in 'data' array must be a JSON object");
                    if (needsLock) {
                        lockManager_.releaseLock(databaseName);
                        std::cout << "Lock released for database: " << databaseName << std::endl;
                    }
                    sendMessage(errorResponse.dump());
                    return;
                }
                
                if (collection->insert(doc)) {
                    insertedCount++;
                } else {
                    std::cerr << "Error: Failed to insert document (schema validation or storage error)" << std::endl;
                    nlohmann::json errorResponse = createErrorResponse("Failed to insert document. Check schema validation and storage limits.");
                    if (needsLock) {
                        lockManager_.releaseLock(databaseName);
                        std::cout << "Lock released for database: " << databaseName << std::endl;
                    }
                    sendMessage(errorResponse.dump());
                    return;
                }
            }
            
            nlohmann::json response = createSuccessResponse("Successfully inserted " + std::to_string(insertedCount) + " document(s)", nlohmann::json::array(), insertedCount);
            if (needsLock) {
                lockManager_.releaseLock(databaseName);
                std::cout << "Lock released for database: " << databaseName << std::endl;
            }
            sendMessage(response.dump());
            
        } else if (operation == "find") {
            nlohmann::json query = request.contains("query") ? request["query"] : nlohmann::json::object();
            
            if (!query.is_object()) {
                nlohmann::json errorResponse = createErrorResponse("Query field must be a JSON object");
                sendMessage(errorResponse.dump());
                return;
            }
            
            Array<nlohmann::json> results = collection->find(query);
            
            nlohmann::json resultArray = nlohmann::json::array();
            for (size_t i = 0; i < results.getLength(); ++i) {
                resultArray.push_back(results.getElement(i));
            }
            
            nlohmann::json response = createSuccessResponse("Found " + std::to_string(resultArray.size()) + " document(s)", resultArray, resultArray.size());
            sendMessage(response.dump());
            
        } else if (operation == "delete") {
            nlohmann::json filter = request.contains("query") ? request["query"] : nlohmann::json::object();
            
            if (!filter.is_object()) {
                nlohmann::json errorResponse = createErrorResponse("Query field must be a JSON object");
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(errorResponse.dump());
                return;
            }
            
            Array<nlohmann::json> beforeResults = collection->find(filter);
            int beforeCount = beforeResults.getLength();
            
            bool success = collection->deleteMany(filter);
            
            Array<nlohmann::json> afterResults = collection->find(filter);
            int afterCount = afterResults.getLength();
            int deletedCount = beforeCount - afterCount;
            
            if (success || deletedCount > 0) {
                nlohmann::json response = createSuccessResponse("Successfully deleted " + std::to_string(deletedCount) + " document(s)", nlohmann::json::array(), deletedCount);
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(response.dump());
            } else {
                std::cerr << "Warning: No documents matched the delete filter" << std::endl;
                nlohmann::json errorResponse = createErrorResponse("No documents matched the filter. No documents were deleted.");
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(errorResponse.dump());
            }
            
        } else if (operation == "update") {
            nlohmann::json filter = request.contains("query") ? request["query"] : nlohmann::json::object();
            nlohmann::json updateDoc = request.contains("update") ? request["update"] : nlohmann::json::object();
            
            if (!filter.is_object()) {
                nlohmann::json errorResponse = createErrorResponse("Query field must be a JSON object");
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(errorResponse.dump());
                return;
            }
            
            if (!updateDoc.is_object() || updateDoc.empty()) {
                nlohmann::json errorResponse = createErrorResponse("Update operation requires 'update' field containing update document");
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(errorResponse.dump());
                return;
            }
            
            Array<nlohmann::json> beforeResults = collection->find(filter);
            int beforeCount = beforeResults.getLength();
            
            bool success = collection->updateMany(filter, updateDoc);
            
            if (success && beforeCount > 0) {
                nlohmann::json response = createSuccessResponse("Successfully updated " + std::to_string(beforeCount) + " document(s)", nlohmann::json::array(), beforeCount);
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(response.dump());
            } else {
                std::cerr << "Warning: No documents matched the update filter or update failed" << std::endl;
                nlohmann::json errorResponse = createErrorResponse("No documents matched the filter or update operation failed.");
                if (needsLock) {
                    lockManager_.releaseLock(databaseName);
                    std::cout << "Lock released for database: " << databaseName << std::endl;
                }
                sendMessage(errorResponse.dump());
            }
            
        } else {
            nlohmann::json errorResponse = createErrorResponse("Unknown operation: '" + operation + "'. Supported operations: insert, find, delete, update");
            if (needsLock) {
                lockManager_.releaseLock(databaseName);
                std::cout << "Lock released for database: " << databaseName << std::endl;
            }
            sendMessage(errorResponse.dump());
        }
    } catch (const std::exception& e) {
        std::cerr << "Error: Exception during operation execution: " << e.what() << std::endl;
        nlohmann::json errorResponse = createErrorResponse("Operation failed: " + std::string(e.what()));
        if (needsLock) {
            lockManager_.releaseLock(databaseName);
            std::cout << "Lock released for database: " << databaseName << std::endl;
        }
        sendMessage(errorResponse.dump());
    }
}

nlohmann::json ClientSession::createErrorResponse(const std::string& message) {
    nlohmann::json response;
    response["status"] = "error";
    response["message"] = message;
    response["data"] = nlohmann::json::array();
    response["count"] = 0;
    return response;
}

nlohmann::json ClientSession::createSuccessResponse(const std::string& message, 
                                                     const nlohmann::json& data, int count) {
    nlohmann::json response;
    response["status"] = "success";
    response["message"] = message;
    response["data"] = data;
    response["count"] = count;
    return response;
}


void ClientSession::processAgentBatch(const nlohmann::json& batch) {
    // Handle SIEM agent batch message format:
    // {"agent_id": "...", "timestamp": "...", "events": [...]}
    
    std::string agentId = batch.value("agent_id", "unknown");
    const nlohmann::json& events = batch["events"];
    
    // Get the security_events collection
    Collection* collection = database_.getCollection("security_events");
    if (!collection) {
        std::cerr << "Error: security_events collection not found" << std::endl;
        nlohmann::json errorResponse = createErrorResponse("Collection 'security_events' not found. Check schema.");
        sendMessage(errorResponse.dump());
        return;
    }
    
    // Use a fixed database name for SIEM events
    std::string databaseName = "siem_db";
    
    // Acquire lock
    std::cout << "Acquiring lock for SIEM agent batch from: " << agentId << std::endl;
    if (!lockManager_.acquireLock(databaseName, std::chrono::milliseconds(10000))) {
        std::cerr << "Error: Failed to acquire database lock for SIEM batch" << std::endl;
        nlohmann::json errorResponse = createErrorResponse("Failed to acquire database lock");
        sendMessage(errorResponse.dump());
        return;
    }
    
    int insertedCount = 0;
    
    try {
        for (const auto& event : events) {
            if (!event.is_object()) {
                continue;
            }
            
            // Add agent_id to each event if not present
            nlohmann::json eventDoc = event;
            if (!eventDoc.contains("agent_id")) {
                eventDoc["agent_id"] = agentId;
            }
            
            if (collection->insert(eventDoc)) {
                insertedCount++;
            } else {
                std::cerr << "Warning: Failed to insert event from agent " << agentId << std::endl;
            }
        }
        
        lockManager_.releaseLock(databaseName);
        std::cout << "Lock released for database: " << databaseName << std::endl;
        
        nlohmann::json response = createSuccessResponse(
            "Inserted " + std::to_string(insertedCount) + " events from agent " + agentId,
            nlohmann::json::array(), insertedCount);
        sendMessage(response.dump());
        
        std::cout << "SIEM Agent " << agentId << ": Inserted " << insertedCount << " events" << std::endl;
        
    } catch (const std::exception& e) {
        lockManager_.releaseLock(databaseName);
        std::cerr << "Error processing SIEM batch: " << e.what() << std::endl;
        nlohmann::json errorResponse = createErrorResponse("Failed to process batch: " + std::string(e.what()));
        sendMessage(errorResponse.dump());
    }
}
