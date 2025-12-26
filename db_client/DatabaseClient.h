#ifndef DATABASECLIENT_H
#define DATABASECLIENT_H

#include <string>
#include "../common/json.hpp"

class DatabaseClient {
public:
    DatabaseClient(const std::string& host, int port, const std::string& database);
    ~DatabaseClient();
    
    bool connect();
    void disconnect();
    void runInteractive();
    bool executeCommand(const std::string& command);
    bool isConnected() const { return connected_; }
    
private:
    std::string host_;
    int port_;
    std::string database_;
    int clientSocket_;
    bool connected_;
    
    bool sendRequest(const nlohmann::json& request);
    nlohmann::json receiveResponse();
    void displayResponse(const nlohmann::json& response);
    bool attemptReconnect(int maxAttempts = 3, int delaySeconds = 2);
};

#endif
