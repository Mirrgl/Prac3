#ifndef CLIENTSESSION_H
#define CLIENTSESSION_H

#include <string>
#include "DocumentDB.h"
#include "DatabaseLockManager.h"
#include "../common/json.hpp"

class ClientSession {
public:
    ClientSession(int clientSocket, DocumentDB& db, DatabaseLockManager& lockManager);
    ~ClientSession();
    
    void handleRequests();
    
private:
    int clientSocket_;
    DocumentDB& database_;
    DatabaseLockManager& lockManager_;
    std::string receiveBuffer_;
    
    std::string receiveMessage();
    bool sendMessage(const std::string& message);
    void processRequest(const nlohmann::json& request);
    void processAgentBatch(const nlohmann::json& batch);
    nlohmann::json createErrorResponse(const std::string& message);
    nlohmann::json createSuccessResponse(const std::string& message, const nlohmann::json& data, int count);
};

#endif