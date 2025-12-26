#ifndef NETWORKCOMMANDPARSER_H
#define NETWORKCOMMANDPARSER_H

#include <string>
#include "../common/Array.h"
#include "../common/json.hpp"

class NetworkCommandParser {
public:
    static nlohmann::json parseCommand(const std::string& command, const std::string& database);
    static void displayResponse(const nlohmann::json& response);
    
private:
    static nlohmann::json createInsertRequest(const std::string& collection, const nlohmann::json& data, const std::string& database);
    static nlohmann::json createFindRequest(const std::string& collection, const nlohmann::json& query, const std::string& database);
    static nlohmann::json createDeleteRequest(const std::string& collection, const nlohmann::json& filter, const std::string& database);
    static nlohmann::json createUpdateRequest(const std::string& collection, const std::string& jsonArg, const std::string& database);
    static nlohmann::json createUpdateRequestFromCommand(const std::string& collection, const std::string& command, const std::string& database);
    
    static std::string extractCollectionName(const std::string& command);
    static std::string extractOperation(const std::string& command);
    static std::string extractJsonArgument(const std::string& command);
    static Array<std::string> extractMultipleJsonArguments(const std::string& command);
};

#endif
