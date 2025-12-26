#ifndef COLLECTION_H
#define COLLECTION_H

#include <string>
#include <filesystem>
#include "../common/json.hpp"
#include "../common/Array.h"
#include "../common/Set.h"
#include "../common/ChainMap.h"
#include "../common/MyPair.h"
#include <fstream>
#include <sstream>
#include <iostream>
#include <algorithm>
#include <random>
#include <climits>

class Collection {
public:
    Collection(const std::string& name, const std::filesystem::path& basePath, size_t tuplesLimit, const nlohmann::json& collectionSchema);
    ~Collection() = default;

    std::string name_;

    bool initialize();
    Array<nlohmann::json> find(const nlohmann::json& filter, const nlohmann::json& projection = nlohmann::json::object(), const nlohmann::json& sort = nlohmann::json::object(), size_t limit = 0);
    nlohmann::json findOne(const nlohmann::json& filter);
    bool insert(const nlohmann::json& doc);
    bool insertMany(const Array<nlohmann::json>& docs);
    bool update(const nlohmann::json& filter, const nlohmann::json& updateDoc, bool multi = false);
    bool updateOne(const nlohmann::json& filter, const nlohmann::json& updateDoc);
    bool updateMany(const nlohmann::json& filter, const nlohmann::json& updateDoc);
    bool deleteOne(const nlohmann::json& filter);
    bool deleteMany(const nlohmann::json& filter);

private:
    std::filesystem::path collectionPath_;
    size_t tuplesLimit_;
    std::string currentDataFile_;
    size_t currentFileLineCount_;
    nlohmann::json collectionSchema_;
    Set<long long> existingIdValues_;

    std::filesystem::path getNextDataFilePath();
    bool matchesFilter(const nlohmann::json& innerDoc, const nlohmann::json& filter);
    nlohmann::json applyProjection(const nlohmann::json& innerDoc, const nlohmann::json& projection);
    void applyUpdate(nlohmann::json& innerDoc, const nlohmann::json& updateDoc);
    bool compareValues(const nlohmann::json& val1, const nlohmann::json& val2, const std::string& op);
    long long generateIdValue();
    bool validateInnerDocStructure(const nlohmann::json& innerDoc);
    static bool validateType(const nlohmann::json& value, const std::string& expectedType);
    static bool validateInnerDocStructure(const nlohmann::json& innerDoc, const nlohmann::json& schemaPart);
    static const size_t INITIAL_ID_SET_CAPACITY = 100;
};

#endif