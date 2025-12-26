#ifndef DOCUMENTDB_H
#define DOCUMENTDB_H

#include <string>
#include <memory>      
#include <filesystem>  
#include "../common/json.hpp"    
#include "../common/ChainMap.h"  
#include "../common/Array.h"     
#include "../common/MyPair.h"

class Collection;

class DocumentDB {
public:
    DocumentDB();
    ~DocumentDB();

    bool loadSchema(const std::string& schemaFilePath);
    bool initializeSchema();
    Collection* getCollection(const std::string& collectionName);

private:
    std::string schemaName_;
    size_t tuplesLimit_;
    std::filesystem::path basePath_;
    ChainMap<std::string, std::unique_ptr<Collection>> collections_;
    nlohmann::json schemaStructure_;
    static const size_t INITIAL_COLLECTION_MAP_CAPACITY = 10;
};

#endif