#include "TCPServer.h"
#include "ClientSession.h"
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <fcntl.h>
#include <iostream>
#include <cstring>
#include <cerrno>
#include <chrono>
#include <thread>

TCPServer::TCPServer(int port, DocumentDB& db)
    : serverSocket_(-1)
    , port_(port)
    , database_(db)
    , running_(false)
    , clientThreads_(10) {
}

TCPServer::~TCPServer() {
    try {
        stop();
    } catch (const std::exception& e) {
        std::cerr << "Error in TCPServer destructor: " << e.what() << std::endl;
    } catch (...) {
        std::cerr << "Unknown error in TCPServer destructor" << std::endl;
    }
}

bool TCPServer::start() {
    if (!createSocket()) {
        return false;
    }
    
    if (!bindSocket()) {
        close(serverSocket_);
        return false;
    }
    
    if (!listenSocket()) {
        close(serverSocket_);
        return false;
    }
    
    running_ = true;
    acceptorThread_ = std::thread(&TCPServer::handleConnections, this);
    
    std::cout << "Server started on port " << port_ << std::endl;
    return true;
}

void TCPServer::stop() {
    if (running_) {
        running_ = false;
        
        if (serverSocket_ != -1) {
            close(serverSocket_);
            serverSocket_ = -1;
        }
        
        if (acceptorThread_.joinable()) {
            try {
                acceptorThread_.join();
            } catch (const std::exception& e) {
                std::cerr << "Warning: Exception while joining acceptor thread: " << e.what() << std::endl;
            }
        }
        
        try {
            cleanupClientThreads();
        } catch (const std::exception& e) {
            std::cerr << "Warning: Exception during client thread cleanup: " << e.what() << std::endl;
        }
        
        std::cout << "Server stopped" << std::endl;
    }
}

bool TCPServer::createSocket() {
    serverSocket_ = socket(AF_INET, SOCK_STREAM, 0);
    if (serverSocket_ < 0) {
        std::cerr << "Error: Failed to create socket - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
        return false;
    }
    
    int opt = 1;
    if (setsockopt(serverSocket_, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt)) < 0) {
        std::cerr << "Warning: Failed to set SO_REUSEADDR - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
    }
    
    return true;
}

bool TCPServer::bindSocket() {
    struct sockaddr_in serverAddr;
    std::memset(&serverAddr, 0, sizeof(serverAddr));
    
    serverAddr.sin_family = AF_INET;
    serverAddr.sin_addr.s_addr = INADDR_ANY;
    serverAddr.sin_port = htons(port_);
    
    if (bind(serverSocket_, (struct sockaddr*)&serverAddr, sizeof(serverAddr)) < 0) {
        std::cerr << "Error: Failed to bind socket to port " << port_ << " - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
        std::cerr << "Possible causes: Port already in use, insufficient permissions, or invalid port number" << std::endl;
        return false;
    }
    
    return true;
}

bool TCPServer::listenSocket() {
    if (listen(serverSocket_, 5) < 0) {
        std::cerr << "Error: Failed to listen on socket - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
        return false;
    }
    
    return true;
}

void TCPServer::handleConnections() {
    int flags = fcntl(serverSocket_, F_GETFL, 0);
    fcntl(serverSocket_, F_SETFL, flags | O_NONBLOCK);
    
    while (running_) {
        struct sockaddr_in clientAddr;
        socklen_t clientAddrLen = sizeof(clientAddr);
        
        int clientSocket = accept(serverSocket_, (struct sockaddr*)&clientAddr, &clientAddrLen);
        
        if (clientSocket < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
                continue;
            } else if (running_) {
                std::cerr << "Error: Failed to accept client connection - errno: " << errno << " (" << strerror(errno) << ")" << std::endl;
            }
            continue;
        }
        
        char clientIP[INET_ADDRSTRLEN];
        inet_ntop(AF_INET, &clientAddr.sin_addr, clientIP, INET_ADDRSTRLEN);
        int clientPort = ntohs(clientAddr.sin_port);
        
        std::cout << "Client connected from " << clientIP << ":" << clientPort << std::endl;
        
        try {
            clientThreads_.addElementEnd(std::thread(&TCPServer::handleClient, this, clientSocket));
        } catch (const std::exception& e) {
            std::cerr << "Error: Failed to create client thread: " << e.what() << std::endl;
            close(clientSocket);
        }
    }
}

void TCPServer::handleClient(int clientSocket) {
    ClientSession session(clientSocket, database_, lockManager_);
    session.handleRequests();
}

void TCPServer::cleanupClientThreads() {
    for (size_t i = 0; i < clientThreads_.getLength(); ++i) {
        try {
            std::thread& t = clientThreads_.getElement(i);
            if (t.joinable()) {
                t.join();
            }
        } catch (const std::exception& e) {
            std::cerr << "Warning: Exception while joining client thread: " << e.what() << std::endl;
        }
    }
    
    while (clientThreads_.getLength() > 0) {
        try {
            clientThreads_.deleteElement(clientThreads_.getLength() - 1);
        } catch (const std::exception& e) {
            std::cerr << "Warning: Exception while cleaning up thread array: " << e.what() << std::endl;
            break;
        }
    }
}