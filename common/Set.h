#ifndef HASHSET_H
#define HASHSET_H

#include <cstddef>
#include <fstream>
#include <string>
#include <sstream>
#include <functional>
using namespace std;

template <typename Type>
struct SetNode {
    Type key;
    SetNode* next;
    SetNode(const Type& k) : key(k), next(nullptr) {}
};

template <typename Type>
struct SetBucket {
    SetNode<Type>* head;
    SetBucket() : head(nullptr) {}
};

template <typename Type>
class Set {
private:
    SetBucket<Type>* table;
    size_t capacity;
    size_t size;

    size_t hashFunction(const Type& key) {
        return std::hash<Type>{}(key) % this->capacity;
    }

    void rehash() {
        size_t newCapacity = this->capacity * 2;
        SetBucket<Type>* newTable = new SetBucket<Type>[newCapacity];

        for (size_t i = 0; i < this->capacity; ++i) {
            SetNode<Type>* currentNode = this->table[i].head;
            while (currentNode != nullptr) {
                SetNode<Type>* nextNode = currentNode->next;
                size_t newIndex = std::hash<Type>{}(currentNode->key) % newCapacity;
                currentNode->next = newTable[newIndex].head;
                newTable[newIndex].head = currentNode;
                currentNode = nextNode;
            }
        }

        delete[] this->table;
        this->table = newTable;
        this->capacity = newCapacity;
    }

public:
    Set(size_t initialCapacity) : capacity(initialCapacity)
                                , size(0) {
        if (capacity < 1) { capacity = 1; }
        table = new SetBucket<Type>[capacity];
    }

    Set(const string& initString) : capacity(initString.size())
                                  , size(0) {
         if (capacity < 1) { capacity = 1; }
         table = new SetBucket<Type>[capacity];
         istringstream iss(initString);
         string temp;
         while (iss >> temp) {
             add(static_cast<Type>(temp));
         }
    }

    ~Set() {
        for (size_t i = 0; i < this->capacity; ++i) {
            SetNode<Type>* currentNode = this->table[i].head;
            while (currentNode != nullptr) {
                SetNode<Type>* next = currentNode->next;
                delete currentNode;
                currentNode = next;
            }
        }
        delete[] this->table;
    }

    void unionSets(Set<Type>* firstSet, Set<Type>* secondSet) {
        for (size_t i = 0; i < firstSet->capacity; i++) {
            SetNode<Type>* currentNode = firstSet->table[i].head;
            while (currentNode != nullptr) {
                add(currentNode->key);
                currentNode = currentNode->next;
            }
        }
        for (size_t i = 0; i < secondSet->capacity; i++) {
            SetNode<Type>* currentNode = secondSet->table[i].head;
            while (currentNode != nullptr) {
                add(currentNode->key);
                currentNode = currentNode->next;
            }
        }
    }

    void crossSets(Set<Type>* firstSet, Set<Type>* secondSet) {
        for (size_t i = 0; i < firstSet->capacity; i++) {
            SetNode<Type>* currentNode = firstSet->table[i].head;
            while (currentNode != nullptr) {
                if (secondSet->isContain(currentNode->key)) {
                     add(currentNode->key);
                }
                currentNode = currentNode->next;
            }
        }
    }

    void differenceSets(Set<Type>* firstSet, Set<Type>* secondSet) {
        for (size_t i = 0; i < firstSet->capacity; i++) {
            SetNode<Type>* currentNode = firstSet->table[i].head;
            while (currentNode != nullptr) {
                if (!secondSet->isContain(currentNode->key)) {
                     add(currentNode->key);
                }
                currentNode = currentNode->next;
            }
        }
    }

    void add(const Type& key) {
        if (this->size >= static_cast<double>(this->capacity) * 0.75) {
            rehash();
        }
        size_t index = hashFunction(key);
        SetNode<Type>* currentNode = this->table[index].head;
        while (currentNode != nullptr) {
            if (currentNode->key == key) {
                return;
            }
            currentNode = currentNode->next;
        }
        SetNode<Type>* newNode = new SetNode<Type>(key);
        newNode->next = this->table[index].head;
        this->table[index].head = newNode;
        this->size++;
    }

    void del(const Type& key) {
        size_t index = hashFunction(key);
        SetNode<Type>* currentNode = this->table[index].head;
        SetNode<Type>* prevNode = nullptr;
        while (currentNode != nullptr) {
            if (currentNode->key == key) {
                if (prevNode == nullptr) {
                    this->table[index].head = currentNode->next;
                } else {
                    prevNode->next = currentNode->next;
                }
                delete currentNode;
                this->size--;
                return;
            }
            prevNode = currentNode;
            currentNode = currentNode->next;
        }
    }

    bool isContain(const Type& key) {
        size_t index = hashFunction(key);
        SetNode<Type>* current = this->table[index].head;
        while (current != nullptr) {
            if (current->key == key) {
                return true;
            }
            current = current->next;
        }
        return false;
    }

    void saveToFile(const string& filename) {
        ofstream file(filename);
        if (!file.is_open()) {
            throw runtime_error("Не удалось открыть файл");
            return;
        }
        for (size_t i = 0; i < this->capacity; ++i) {
            SetNode<Type>* current = this->table[i].head;
            while (current != nullptr) {
                file << current->key << endl;
                current = current->next;
            }
        }
        file.close();
    }

    void erase(const Type& key) {
        del(key);
    }
};

#endif