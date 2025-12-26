#ifndef TCPSERVER_H
#define TCPSERVER_H

#include <string>
#include <atomic>
#include <thread>
#include <memory>
#include "DocumentDB.h"
#include "DatabaseLockManager.h"
#include "../common/Array.h"

class TCPServer {
public:
    TCPServer(int port, DocumentDB& db);
    ~TCPServer();
    
    bool start();
    void stop();
    void handleConnections();
    
private:
    int serverSocket_;
    int port_;
    DocumentDB& database_;
    std::atomic<bool> running_;
    std::thread acceptorThread_;
    DatabaseLockManager lockManager_;
    Array<std::thread> clientThreads_;
    
    bool createSocket();
    bool bindSocket();
    bool listenSocket();
    void handleClient(int clientSocket);
    void cleanupClientThreads();
};

#endif