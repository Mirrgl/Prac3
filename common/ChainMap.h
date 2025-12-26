#pragma once
#include <cstddef>
#include <fstream>
#include <string>
#include <sstream>
#include <functional> 
#include "Array.h"    
#include "json.hpp"   
#include <memory>    
#include "MyPair.h"
using namespace std;

template<typename KeyType, typename DataType>
struct ChainNode {
    KeyType key;
    DataType data;
    ChainNode<KeyType, DataType>* next;

    ChainNode(const KeyType& k, DataType d) : key(k), data(std::move(d)), next(nullptr) {}
};

template<typename KeyType, typename DataType>
struct Bucket {
    ChainNode<KeyType, DataType>* head;
    Bucket() : head(nullptr) {}
};

template<typename KeyType, typename DataType>
class ChainMap {
private:
    Bucket<KeyType, DataType>* table;
    size_t capacity;
    size_t size;

    size_t hashFunction(const KeyType& key) {
        return std::hash<KeyType>{}(key) % this->capacity;
    }

    void rehash() {
        size_t newCapacity = this->capacity * 2;
        Bucket<KeyType, DataType>* newTable = new Bucket<KeyType, DataType>[newCapacity];

        for (size_t i = 0; i < this->capacity; ++i) {
            ChainNode<KeyType, DataType>* current = this->table[i].head;
            while (current != nullptr) {
                ChainNode<KeyType, DataType>* next = current->next;
                size_t newIndex = std::hash<KeyType>{}(current->key) % newCapacity;
                current->next = newTable[newIndex].head;
                newTable[newIndex].head = current;
                current = next;
            }
        }

        delete[] this->table;
        this->table = newTable;
        this->capacity = newCapacity;
    }

public:
    ChainMap(size_t initialCapacity) : capacity(initialCapacity)
                                     , size(0) {
        if (capacity < 1) { capacity = 1; }
        table = new Bucket<KeyType, DataType>[capacity];
    }

    ~ChainMap() {
        for (size_t i = 0; i < this->capacity; ++i) {
            ChainNode<KeyType, DataType>* current = this->table[i].head;
            while (current != nullptr) {
                ChainNode<KeyType, DataType>* next = current->next;
                delete current;
                current = next;
            }
        }
        delete[] this->table;
    }

    void put(const KeyType& key, DataType data) {
        if (this->size >= static_cast<double>(this->capacity) * 0.75) {
            rehash();
        }
        size_t index = hashFunction(key);
        ChainNode<KeyType, DataType>* current = this->table[index].head;
        while (current != nullptr) {
            if (current->key == key) {
                current->data = std::move(data);
                return;
            }
            current = current->next;
        }
        ChainNode<KeyType, DataType>* newNode = new ChainNode<KeyType, DataType>(key, std::move(data));
        newNode->next = this->table[index].head;
        this->table[index].head = newNode;
        this->size++;
    }

    DataType* get(const KeyType& key) {
        size_t index = hashFunction(key);
        ChainNode<KeyType, DataType>* current = this->table[index].head;
        while (current != nullptr) {
            if (current->key == key) {
                return &(current->data);
            }
            current = current->next;
        }
        return nullptr;
    }

    Array<MyPair<KeyType, DataType*>> getAllItems() {
        Array<MyPair<KeyType, DataType*>> items(this->size);
        for (size_t i = 0; i < this->capacity; ++i) {
            ChainNode<KeyType, DataType>* current = this->table[i].head;
            while (current != nullptr) {
                items.addElementEnd(MyPair(current->key, &(current->data)));
                current = current->next;
            }
        }
        return items;
    }

    void del(const KeyType& key) {
        size_t index = hashFunction(key);
        ChainNode<KeyType, DataType>* current = this->table[index].head;
        ChainNode<KeyType, DataType>* prev = nullptr;
        while (current != nullptr) {
            if (current->key == key) {
                if (prev == nullptr) {
                    this->table[index].head = current->next;
                } else {
                    prev->next = current->next;
                }
                delete current;
                this->size--;
                return;
            }
            prev = current;
            current = current->next;
        }
    }

    bool isContain(const KeyType& key) {
        return get(key) != nullptr;
    }

    void saveToFile(const string& filename) {
        ofstream file(filename);
        if (!file.is_open()) {
            throw runtime_error("Cannot open file");
            return;
        }
        for (size_t i = 0; i < this->capacity; ++i) {
            ChainNode<KeyType, DataType>* current = this->table[i].head;
            while (current != nullptr) {
                file << current->key << endl;
                current = current->next;
            }
        }
        file.close();
    }
};