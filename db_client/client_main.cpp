#include "DatabaseClient.h"
#include "NetworkCommandParser.h"
#include <iostream>
#include <string>
#include <cstring>

void printUsage(const char* programName) {
    std::cout << "Usage: " << programName << " [OPTIONS]" << std::endl;
    std::cout << std::endl;
    std::cout << "Options:" << std::endl;
    std::cout << "  -h, --host HOST      Server host address (default: 127.0.0.1)" << std::endl;
    std::cout << "  -p, --port PORT      Server port number (default: 8080)" << std::endl;
    std::cout << "  -d, --database DB    Database name (required)" << std::endl;
    std::cout << "  -c, --command CMD    Execute single command and exit (batch mode)" << std::endl;
    std::cout << "  --help               Display this help message" << std::endl;
    std::cout << std::endl;
    std::cout << "Examples:" << std::endl;
    std::cout << "  " << programName << " -d mydb" << std::endl;
    std::cout << "  " << programName << " -h 192.168.1.100 -p 9000 -d mydb" << std::endl;
    std::cout << "  " << programName << " -d mydb -c \"db.users.find({})\"" << std::endl;
}

int main(int argc, char* argv[]) {
    std::string host = "127.0.0.1";
    int port = 8080;
    std::string database;
    std::string command;
    bool batchMode = false;
    
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        
        if (arg == "--help") {
            printUsage(argv[0]);
            return 0;
        } else if (arg == "-h" || arg == "--host") {
            if (i + 1 < argc) {
                host = argv[++i];
            } else {
                std::cerr << "Error: " << arg << " requires an argument" << std::endl;
                printUsage(argv[0]);
                return 1;
            }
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
        } else if (arg == "-d" || arg == "--database") {
            if (i + 1 < argc) {
                database = argv[++i];
            } else {
                std::cerr << "Error: " << arg << " requires an argument" << std::endl;
                printUsage(argv[0]);
                return 1;
            }
        } else if (arg == "-c" || arg == "--command") {
            if (i + 1 < argc) {
                command = argv[++i];
                batchMode = true;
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
    
    if (database.empty()) {
        std::cerr << "Error: Database name is required" << std::endl;
        printUsage(argv[0]);
        return 1;
    }
    
    DatabaseClient client(host, port, database);
    
    if (!client.connect()) {
        return 1;
    }
    
    if (batchMode) {
        if (!client.executeCommand(command)) {
            return 1;
        }
    } else {
        client.runInteractive();
    }
    
    client.disconnect();
    return 0;
}
