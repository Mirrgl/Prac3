#include "NetworkCommandParser.h"
#include <iostream>
#include <sstream>

nlohmann::json NetworkCommandParser::parseCommand(const std::string& command, const std::string& database) {
    std::string collection = extractCollectionName(command);
    if (collection.empty()) {
        throw std::runtime_error("Invalid command format: cannot extract collection name");
    }
    
    std::string operation = extractOperation(command);
    if (operation.empty()) {
        throw std::runtime_error("Invalid command format: cannot extract operation");
    }
    
    std::string jsonArg = extractJsonArgument(command);
    
    if (operation == "insert" || operation == "insertOne") {
        if (jsonArg.empty()) {
            throw std::runtime_error("Insert operation requires a document argument");
        }
        nlohmann::json data = nlohmann::json::parse(jsonArg);
        return createInsertRequest(collection, data, database);
    } else if (operation == "find") {
        nlohmann::json query = jsonArg.empty() ? nlohmann::json::object() : nlohmann::json::parse(jsonArg);
        return createFindRequest(collection, query, database);
    } else if (operation == "delete" || operation == "deleteMany") {
        nlohmann::json filter = jsonArg.empty() ? nlohmann::json::object() : nlohmann::json::parse(jsonArg);
        return createDeleteRequest(collection, filter, database);
    } else if (operation == "update" || operation == "updateMany") {
        if (jsonArg.empty()) {
            throw std::runtime_error("Update operation requires arguments");
        }
        return createUpdateRequestFromCommand(collection, command, database);
    } else {
        throw std::runtime_error("Unknown operation: " + operation);
    }
}

void NetworkCommandParser::displayResponse(const nlohmann::json& response) {
    if (response.empty()) {
        std::cerr << "Error: Empty response" << std::endl;
        return;
    }
    
    if (!response.contains("status")) {
        std::cerr << "Error: Invalid response format (missing status)" << std::endl;
        return;
    }
    
    std::string status = response["status"];
    std::string message = response.contains("message") ? response["message"].get<std::string>() : "";
    
    if (status == "error") {
        std::cerr << "Error: " << message << std::endl;
        return;
    }
    
    std::cout << message << std::endl;
    
    if (response.contains("count")) {
        int count = response["count"];
        std::cout << "Count: " << count << std::endl;
    }
    
    if (response.contains("data") && response["data"].is_array() && !response["data"].empty()) {
        std::cout << "Results:" << std::endl;
        for (const auto& doc : response["data"]) {
            std::cout << "  " << doc.dump() << std::endl;
        }
    }
}

nlohmann::json NetworkCommandParser::createInsertRequest(const std::string& collection, const nlohmann::json& data, const std::string& database) {
    nlohmann::json request;
    request["database"] = database;
    request["operation"] = "insert";
    request["collection"] = collection;
    request["data"] = nlohmann::json::array();
    request["data"].push_back(data);
    return request;
}

nlohmann::json NetworkCommandParser::createFindRequest(const std::string& collection, const nlohmann::json& query, const std::string& database) {
    nlohmann::json request;
    request["database"] = database;
    request["operation"] = "find";
    request["collection"] = collection;
    request["query"] = query;
    return request;
}

nlohmann::json NetworkCommandParser::createDeleteRequest(const std::string& collection, const nlohmann::json& filter, const std::string& database) {
    nlohmann::json request;
    request["database"] = database;
    request["operation"] = "delete";
    request["collection"] = collection;
    request["query"] = filter;
    return request;
}

nlohmann::json NetworkCommandParser::createUpdateRequest(const std::string& collection, const std::string& jsonArg, const std::string& database) {
    nlohmann::json args = nlohmann::json::parse(jsonArg);
    
    nlohmann::json request;
    request["database"] = database;
    request["operation"] = "update";
    request["collection"] = collection;
    
    if (args.is_object() && (args.contains("$set") || args.contains("$inc") || args.contains("$unset"))) {
        request["query"] = nlohmann::json::object();
        request["update"] = args;
    } else if (args.is_object() && args.contains("filter") && args.contains("update")) {
        request["query"] = args["filter"];
        request["update"] = args["update"];
    } else {
        request["query"] = nlohmann::json::object();
        request["update"] = args;
    }
    
    return request;
}

nlohmann::json NetworkCommandParser::createUpdateRequestFromCommand(const std::string& collection, const std::string& command, const std::string& database) {
    Array<std::string> jsonArgs = extractMultipleJsonArguments(command);
    
    nlohmann::json request;
    request["database"] = database;
    request["operation"] = "update";
    request["collection"] = collection;
    
    if (jsonArgs.getLength() == 1) {
        nlohmann::json args = nlohmann::json::parse(jsonArgs.getElement(0));
        
        if (args.is_object() && (args.contains("$set") || args.contains("$inc") || args.contains("$unset"))) {
            request["query"] = nlohmann::json::object();
            request["update"] = args;
        } else if (args.is_object() && args.contains("filter") && args.contains("update")) {
            request["query"] = args["filter"];
            request["update"] = args["update"];
        } else {
            request["query"] = nlohmann::json::object();
            request["update"] = args;
        }
    } else if (jsonArgs.getLength() == 2) {
        nlohmann::json filter = nlohmann::json::parse(jsonArgs.getElement(0));
        nlohmann::json updateDoc = nlohmann::json::parse(jsonArgs.getElement(1));
        
        request["query"] = filter;
        request["update"] = updateDoc;
    } else {
        throw std::runtime_error("Update operation requires 1 or 2 JSON arguments");
    }
    
    return request;
}

std::string NetworkCommandParser::extractCollectionName(const std::string& command) {
    size_t start = command.find("db.");
    if (start == std::string::npos) {
        return "";
    }
    start += 3;
    
    size_t end = command.find(".", start);
    if (end == std::string::npos) {
        return "";
    }
    
    return command.substr(start, end - start);
}

std::string NetworkCommandParser::extractOperation(const std::string& command) {
    size_t firstParen = command.find("(");
    if (firstParen == std::string::npos) {
        return "";
    }
    
    size_t lastDotBeforeParen = command.rfind(".", firstParen);
    if (lastDotBeforeParen == std::string::npos) {
        return "";
    }
    
    size_t operationStart = lastDotBeforeParen + 1;
    return command.substr(operationStart, firstParen - operationStart);
}

std::string NetworkCommandParser::extractJsonArgument(const std::string& command) {
    size_t start = command.find('(');
    size_t end = command.rfind(')');
    
    if (start == std::string::npos || end == std::string::npos || end <= start) {
        return "";
    }
    
    std::string argsStr = command.substr(start + 1, end - start - 1);
    
    size_t firstNonSpace = argsStr.find_first_not_of(" \t\n\r");
    if (firstNonSpace == std::string::npos) {
        return "";
    }
    
    size_t lastNonSpace = argsStr.find_last_not_of(" \t\n\r");
    argsStr = argsStr.substr(firstNonSpace, lastNonSpace - firstNonSpace + 1);
    
    if (!argsStr.empty() && argsStr[0] == '{') {
        return argsStr;
    }
    
    return "";
}

Array<std::string> NetworkCommandParser::extractMultipleJsonArguments(const std::string& command) {
    Array<std::string> jsonArgs;
    
    size_t start = command.find('(');
    size_t end = command.rfind(')');
    
    if (start == std::string::npos || end == std::string::npos || end <= start) {
        return jsonArgs;
    }
    
    std::string argsStr = command.substr(start + 1, end - start - 1);
    
    size_t firstNonSpace = argsStr.find_first_not_of(" \t\n\r");
    if (firstNonSpace == std::string::npos) {
        return jsonArgs;
    }
    
    size_t lastNonSpace = argsStr.find_last_not_of(" \t\n\r");
    argsStr = argsStr.substr(firstNonSpace, lastNonSpace - firstNonSpace + 1);
    
    size_t pos = 0;
    while (pos < argsStr.length()) {
        while (pos < argsStr.length() && std::isspace(argsStr[pos])) {
            pos++;
        }
        
        if (pos >= argsStr.length()) break;
        
        if (argsStr[pos] == '{') {
            size_t jsonStart = pos;
            int braceCount = 0;
            bool inString = false;
            bool escaped = false;
            
            while (pos < argsStr.length()) {
                char c = argsStr[pos];
                
                if (!inString) {
                    if (c == '{') {
                        braceCount++;
                    } else if (c == '}') {
                        braceCount--;
                        if (braceCount == 0) {
                            std::string jsonObj = argsStr.substr(jsonStart, pos - jsonStart + 1);
                            jsonArgs.addElementEnd(jsonObj);
                            pos++;
                            break;
                        }
                    } else if (c == '"') {
                        inString = true;
                    }
                } else {
                    if (escaped) {
                        escaped = false;
                    } else if (c == '\\') {
                        escaped = true;
                    } else if (c == '"') {
                        inString = false;
                    }
                }
                pos++;
            }
        } else {
            pos++;
        }
        
        while (pos < argsStr.length() && (argsStr[pos] == ',' || std::isspace(argsStr[pos]))) {
            pos++;
        }
    }
    
    return jsonArgs;
}
