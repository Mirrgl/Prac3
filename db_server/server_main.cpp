#include "DocumentDB.h"
#include "TCPServer.h"
#include <iostream>
#include <string>
#include <csignal>
#include <atomic>
#include <chrono>
#include <thread>

TCPServer* g_server = nullptr;
std::atomic<bool> g_shutdownRequested(false);

void signalHandler(int signal) {
    if (signal == SIGINT || signal == SIGTERM) {
        std::cout << "\nShutdown signal received. Stopping server..." << std::endl;
        g_shutdownRequested = true;
        
        static bool firstSignal = true;
        if (!firstSignal) {
            std::cout << "Force shutdown..." << std::endl;
            exit(1);
        }
        firstSignal = false;
        
        if (g_server) {
            try {
                g_server->stop();
            } catch (const std::exception& e) {
                std::cerr << "Error during server shutdown: " << e.what() << std::endl;
                exit(1);
            }
        }
    }
}

void printUsage(const char* programName) {
    std::cout << "Usage: " << programName << " [OPTIONS]" << std::endl;
    std::cout << std::endl;
    std::cout << "Options:" << std::endl;
    std::cout << "  -p, --port PORT      Server port number (default: 8080)" << std::endl;
    std::cout << "  -s, --schema FILE    Schema file path (default: schema.json)" << std::endl;
    std::cout << "  --help               Display this help message" << std::endl;
    std::cout << std::endl;
    std::cout << "Examples:" << std::endl;
    std::cout << "  " << programName << std::endl;
    std::cout << "  " << programName << " -p 9000" << std::endl;
    std::cout << "  " << programName << " -p 8080 -s myschema.json" << std::endl;
}

int main(int argc, char* argv[]) {
    int port = 8080;
    std::string schemaFile = "schema.json";
    
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        
        if (arg == "--help") {
            printUsage(argv[0]);
            return 0;
        } else if (arg == "-p" || arg == "--port") {
            if (i + 1 < argc) {
                try {
                    port = std::stoi(argv[++i]);
                    if (port <= 0 || port > 65535) {
                        std::cerr << "Error: Port must be between 1 and 65535" << std::endl;
                        return 1;
                    }
                } catch (const std::exception& e) {
                    std::cerr << "Error: Invalid port number" << std::endl;
                    return 1;
                }
            } else {
                std::cerr << "Error: " << arg << " requires an argument" << std::endl;
                printUsage(argv[0]);
                return 1;
            }
        } else if (arg == "-s" || arg == "--schema") {
            if (i + 1 < argc) {
                schemaFile = argv[++i];
            } else {
                std::cerr << "Error: " << arg << " requires an argument" << std::endl;
                printUsage(argv[0]);
                return 1;
            }
        } else {
            std::cerr << "Error: Unknown option: " << arg << std::endl;
            printUsage(argv[0]);
            return 1;
        }
    }
    
    DocumentDB db;
    
    std::cout << "Loading schema from " << schemaFile << "..." << std::endl;
    if (!db.loadSchema(schemaFile)) {
        std::cerr << "Error: Failed to load schema from " << schemaFile << std::endl;
        return 1;
    }
    
    std::cout << "Initializing schema..." << std::endl;
    if (!db.initializeSchema()) {
        std::cerr << "Error: Failed to initialize schema" << std::endl;
        return 1;
    }
    
    std::cout << "Schema initialized successfully" << std::endl;
    
    TCPServer server(port, db);
    g_server = &server;
    
    std::signal(SIGINT, signalHandler);
    std::signal(SIGTERM, signalHandler);
    std::signal(SIGPIPE, SIG_IGN);  // Ignore SIGPIPE from disconnected clients
    
    std::cout << "Starting database server on port " << port << "..." << std::endl;
    if (!server.start()) {
        std::cerr << "Error: Failed to start server" << std::endl;
        return 1;
    }
    
    std::cout << "Server is running. Press Ctrl+C to stop." << std::endl;
    
    while (!g_shutdownRequested) {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    
    std::cout << "Server shutdown complete" << std::endl;
    return 0;
}
