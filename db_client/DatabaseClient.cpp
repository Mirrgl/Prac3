#include "DatabaseClient.h"
#include "../common/MessageFraming.h"
#include "NetworkCommandParser.h"
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <iostream>
#include <cstring>
#include <cerrno>
#include <thread>
#include <chrono>

DatabaseClient::DatabaseClient(const std::string& host, int port, const std::string& database)
    : host_(host)
    , port_(port)
    , database_(database)
    , clientSocket_(-1)
    , connected_(false) {
}

DatabaseClient::~DatabaseClient() {
    disconnect();
}

bool DatabaseClient::connect() {
    if (port_ < 1 || port_ > 65535) {
        std::cerr << "Error: Invalid port number " << port_ << ". Port must be between 1 and 65535." << std::endl;
        return false;
    }
    
    if (host_.empty()) {
        std::cerr << "Error: Host address cannot be empty" << std::endl;
        return false;
    }
    
    clientSocket_ = socket(AF_INET, SOCK_STREAM, 0);
    if (clientSocket_ < 0) {
        std::cerr << "Error: Failed to create socket - errno: " << errno 
                  << " (" << strerror(errno) << ")" << std::endl;
        return false;
    }
    
    struct sockaddr_in serverAddr;
    std::memset(&serverAddr, 0, sizeof(serverAddr));
    serverAddr.sin_family = AF_INET;
    serverAddr.sin_port = htons(port_);
    
    int ptonResult = inet_pton(AF_INET, host_.c_str(), &serverAddr.sin_addr);
    if (ptonResult <= 0) {
        if (ptonResult == 0) {
            std::cerr << "Error: Invalid IPv4 address format: " << host_ << std::endl;
        } else {
            std::cerr << "Error: Address conversion failed - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
        }
        close(clientSocket_);
        clientSocket_ = -1;
        return false;
    }
    
    std::cout << "Attempting to connect to " << host_ << ":" << port_ << "..." << std::endl;
    
    if (::connect(clientSocket_, (struct sockaddr*)&serverAddr, sizeof(serverAddr)) < 0) {
        std::cerr << "Error: Connection failed to " << host_ << ":" << port_ << " - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
        std::cerr << "Possible causes: Server not running, firewall blocking connection, or incorrect address/port" << std::endl;
        close(clientSocket_);
        clientSocket_ = -1;
        return false;
    }
    
    connected_ = true;
    std::cout << "Successfully connected to server at " << host_ << ":" << port_ << std::endl;
    return true;
}

void DatabaseClient::disconnect() {
    if (clientSocket_ != -1) {
        close(clientSocket_);
        clientSocket_ = -1;
        connected_ = false;
        std::cout << "Disconnected from server" << std::endl;
    }
}

bool DatabaseClient::attemptReconnect(int maxAttempts, int delaySeconds) {
    std::cout << "Connection lost. Attempting to reconnect..." << std::endl;
    
    for (int attempt = 1; attempt <= maxAttempts; ++attempt) {
        std::cout << "Reconnection attempt " << attempt << " of " << maxAttempts << "..." << std::endl;
        
        if (clientSocket_ != -1) {
            close(clientSocket_);
            clientSocket_ = -1;
            connected_ = false;
        }
        
        if (attempt > 1) {
            std::this_thread::sleep_for(std::chrono::seconds(delaySeconds));
        }
        
        if (connect()) {
            std::cout << "Reconnection successful!" << std::endl;
            return true;
        }
    }
    
    std::cerr << "Failed to reconnect after " << maxAttempts << " attempts" << std::endl;
    return false;
}

bool DatabaseClient::sendRequest(const nlohmann::json& request) {
    if (!connected_ || clientSocket_ < 0) {
        std::cerr << "Error: Not connected to server. Please connect first." << std::endl;
        return false;
    }
    
    try {
        std::string requestStr = request.dump();
        std::string framedMessage = MessageFraming::frameMessage(requestStr);
        
        size_t totalSent = 0;
        while (totalSent < framedMessage.size()) {
            ssize_t sent = send(clientSocket_, framedMessage.c_str() + totalSent,
                               framedMessage.size() - totalSent, 0);
            
            if (sent < 0) {
                std::cerr << "Error: Failed to send request - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
                connected_ = false;
                return false;
            }
            
            if (sent == 0) {
                std::cerr << "Error: Connection closed by server while sending request" << std::endl;
                connected_ = false;
                return false;
            }
            
            totalSent += sent;
        }
        
        return true;
    } catch (const std::runtime_error& e) {
        std::cerr << "Error: Failed to frame request message: " << e.what() << std::endl;
        return false;
    } catch (const std::exception& e) {
        std::cerr << "Error: Unexpected error while sending request: " << e.what() << std::endl;
        return false;
    }
}

nlohmann::json DatabaseClient::receiveResponse() {
    if (!connected_ || clientSocket_ < 0) {
        std::cerr << "Error: Not connected to server. Please connect first." << std::endl;
        return nlohmann::json();
    }
    
    std::string receiveBuffer;
    char buffer[4096];
    
    while (true) {
        ssize_t bytesRead = recv(clientSocket_, buffer, sizeof(buffer), 0);
        
        if (bytesRead < 0) {
            std::cerr << "Error: Failed to receive response - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
            connected_ = false;
            return nlohmann::json();
        }
        
        if (bytesRead == 0) {
            std::cerr << "Error: Connection closed by server" << std::endl;
            connected_ = false;
            return nlohmann::json();
        }
        
        receiveBuffer.append(buffer, bytesRead);
        
        if (receiveBuffer.size() > 10 * 1024 * 1024) {
            std::cerr << "Error: Receive buffer exceeded maximum size (10MB). Possible malformed response." << std::endl;
            connected_ = false;
            return nlohmann::json();
        }
        
        if (MessageFraming::hasCompleteMessage(receiveBuffer)) {
            size_t bytesConsumed = 0;
            std::string message;
            
            try {
                message = MessageFraming::extractMessage(receiveBuffer, bytesConsumed);
            } catch (const std::exception& e) {
                std::cerr << "Error: Failed to extract message: " << e.what() << std::endl;
                connected_ = false;
                return nlohmann::json();
            }
            
            if (!message.empty()) {
                try {
                    return nlohmann::json::parse(message);
                } catch (const nlohmann::json::parse_error& e) {
                    std::cerr << "Error: Failed to parse response JSON at byte " << e.byte << ": " << e.what() << std::endl;
                    std::cerr << "Response message: " << message.substr(0, 200) << (message.size() > 200 ? "..." : "") << std::endl;
                    return nlohmann::json();
                }
            }
        }
    }
}

void DatabaseClient::displayResponse(const nlohmann::json& response) {
    if (response.empty()) {
        std::cerr << "Error: Received empty response from server" << std::endl;
        return;
    }
    
    if (!response.contains("status")) {
        std::cerr << "Error: Invalid response format - missing 'status' field" << std::endl;
        std::cerr << "Response: " << response.dump() << std::endl;
        return;
    }
    
    if (!response["status"].is_string()) {
        std::cerr << "Error: Invalid response format - 'status' field must be a string" << std::endl;
        return;
    }
    
    std::string status = response["status"];
    std::string message = response.contains("message") && response["message"].is_string() ? response["message"].get<std::string>() : "No message provided";
    
    if (status == "error") {
        std::cerr << "Server Error: " << message << std::endl;
        return;
    }
    
    if (status != "success") {
        std::cerr << "Warning: Unknown status '" << status << "'" << std::endl;
    }
    
    std::cout << message << std::endl;
    
    if (response.contains("count")) {
        if (response["count"].is_number()) {
            int count = response["count"];
            std::cout << "Count: " << count << std::endl;
        } else {
            std::cerr << "Warning: 'count' field is not a number" << std::endl;
        }
    }
    
    if (response.contains("data")) {
        if (!response["data"].is_array()) {
            std::cerr << "Warning: 'data' field is not an array" << std::endl;
        } else if (!response["data"].empty()) {
            std::cout << "Results:" << std::endl;
            int displayCount = 0;
            for (const auto& doc : response["data"]) {
                std::cout << "  " << doc.dump() << std::endl;
                displayCount++;
                
                if (displayCount >= 100) {
                    std::cout << "  ... (" << (response["data"].size() - 100) << " more results not displayed)" << std::endl;
                    break;
                }
            }
        }
    }
}

void DatabaseClient::runInteractive() {
    if (!connected_) {
        std::cerr << "Error: Not connected to server" << std::endl;
        return;
    }
    
    std::cout << "Interactive mode. Type 'exit' or 'quit' to disconnect." << std::endl;
    std::cout << "Database: " << database_ << std::endl;
    std::cout << std::endl;
    
    std::string line;
    while (true) {
        if (!connected_) {
            std::cerr << "Connection lost." << std::endl;
            
            if (!attemptReconnect()) {
                std::cerr << "Unable to reconnect. Exiting interactive mode." << std::endl;
                break;
            }
            
            continue;
        }
        
        std::cout << database_ << "> ";
        
        if (!std::getline(std::cin, line)) {
            break;
        }
        
        size_t start = line.find_first_not_of(" \t\r\n");
        if (start == std::string::npos) {
            continue;
        }
        line = line.substr(start);
        
        size_t end = line.find_last_not_of(" \t\r\n");
        if (end != std::string::npos) {
            line = line.substr(0, end + 1);
        }
        
        if (line == "exit" || line == "quit") {
            std::cout << "Exiting interactive mode" << std::endl;
            break;
        }
        
        if (line.empty()) {
            continue;
        }
        
        if (!executeCommand(line)) {
            if (!connected_) {
                std::cerr << "Command failed due to connection error." << std::endl;
            }
        }
    }
}

bool DatabaseClient::executeCommand(const std::string& command) {
    if (!connected_) {
        std::cerr << "Error: Not connected to server. Please connect first." << std::endl;
        return false;
    }
    
    if (command.empty()) {
        std::cerr << "Error: Command cannot be empty" << std::endl;
        return false;
    }
    
    try {
        nlohmann::json request = NetworkCommandParser::parseCommand(command, database_);
        
        if (request.empty() || !request.contains("operation")) {
            std::cerr << "Error: Failed to parse command. Please check command syntax." << std::endl;
            std::cerr << "Example: db.collection.insert({\"field\":\"value\"})" << std::endl;
            return false;
        }
        
        if (!sendRequest(request)) {
            std::cerr << "Error: Failed to send request to server" << std::endl;
            return false;
        }
        
        nlohmann::json response = receiveResponse();
        
        if (response.empty()) {
            std::cerr << "Error: Failed to receive valid response from server" << std::endl;
            return false;
        }
        
        displayResponse(response);
        
        return true;
    } catch (const std::exception& e) {
        std::cerr << "Error: Unexpected exception while executing command: " << e.what() << std::endl;
        return false;
    }
}
