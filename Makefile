BIN_DIR = bin
SERVER_TARGET = $(BIN_DIR)/db_server
CLIENT_TARGET = $(BIN_DIR)/db_client
AGENT_TARGET = $(BIN_DIR)/siem_agent

CXX = g++
CXXFLAGS = -std=c++17 -pthread -O2 -DNDEBUG

COMMON_DIR = common
SERVER_DIR = db_server
CLIENT_DIR = db_client
AGENT_DIR = agent

COMMON_SOURCES = $(COMMON_DIR)/MessageFraming.cpp

SERVER_SOURCES = $(SERVER_DIR)/server_main.cpp \
                 $(SERVER_DIR)/TCPServer.cpp \
                 $(SERVER_DIR)/ClientSession.cpp \
                 $(SERVER_DIR)/DocumentDB.cpp \
                 $(SERVER_DIR)/Collection.cpp \
                 $(SERVER_DIR)/DatabaseLockManager.cpp

CLIENT_SOURCES = $(CLIENT_DIR)/client_main.cpp \
                 $(CLIENT_DIR)/DatabaseClient.cpp \
                 $(CLIENT_DIR)/NetworkCommandParser.cpp

AGENT_SOURCES = $(AGENT_DIR)/agent_main.cpp \
                $(AGENT_DIR)/SIEMAgent.cpp \
                $(AGENT_DIR)/LogCollector.cpp \
                $(AGENT_DIR)/EventBuffer.cpp \
                $(AGENT_DIR)/PositionTracker.cpp \
                $(AGENT_DIR)/Sender.cpp \
                $(AGENT_DIR)/ConfigManager.cpp \
                $(AGENT_DIR)/SecurityEvent.cpp \
                $(AGENT_DIR)/LogParser.cpp \
                $(AGENT_DIR)/AuditdParser.cpp \
                $(AGENT_DIR)/SyslogParser.cpp \
                $(AGENT_DIR)/BashHistoryParser.cpp

COMMON_OBJECTS = $(COMMON_SOURCES:.cpp=.o)
SERVER_OBJECTS = $(SERVER_SOURCES:.cpp=.o)
CLIENT_OBJECTS = $(CLIENT_SOURCES:.cpp=.o)
AGENT_OBJECTS = $(AGENT_SOURCES:.cpp=.o)

INCLUDES = -I$(COMMON_DIR) -I.

all: $(BIN_DIR) $(SERVER_TARGET) $(CLIENT_TARGET) $(AGENT_TARGET)

$(BIN_DIR):
	mkdir -p $(BIN_DIR)

$(SERVER_TARGET): $(SERVER_OBJECTS) $(COMMON_OBJECTS)
	$(CXX) $(CXXFLAGS) $^ -o $@

$(CLIENT_TARGET): $(CLIENT_OBJECTS) $(COMMON_OBJECTS)
	$(CXX) $(CXXFLAGS) $^ -o $@

$(AGENT_TARGET): $(AGENT_OBJECTS) $(COMMON_OBJECTS)
	$(CXX) $(CXXFLAGS) $^ -o $@

$(COMMON_DIR)/%.o: $(COMMON_DIR)/%.cpp
	$(CXX) $(CXXFLAGS) $(INCLUDES) -c $< -o $@

$(SERVER_DIR)/%.o: $(SERVER_DIR)/%.cpp
	$(CXX) $(CXXFLAGS) $(INCLUDES) -I$(SERVER_DIR) -c $< -o $@

$(CLIENT_DIR)/%.o: $(CLIENT_DIR)/%.cpp
	$(CXX) $(CXXFLAGS) $(INCLUDES) -I$(CLIENT_DIR) -c $< -o $@

$(AGENT_DIR)/%.o: $(AGENT_DIR)/%.cpp
	$(CXX) $(CXXFLAGS) $(INCLUDES) -I$(AGENT_DIR) -c $< -o $@

clean:
	rm -f $(COMMON_OBJECTS) $(SERVER_OBJECTS) $(CLIENT_OBJECTS) $(AGENT_OBJECTS)
	rm -f $(SERVER_TARGET) $(CLIENT_TARGET) $(AGENT_TARGET)

install: all
	mkdir -p /usr/local/bin
	cp $(SERVER_TARGET) /usr/local/bin/
	cp $(CLIENT_TARGET) /usr/local/bin/
	cp $(AGENT_TARGET) /usr/local/bin/

install-agent: $(AGENT_TARGET)
	mkdir -p /usr/local/bin
	cp $(AGENT_TARGET) /usr/local/bin/

rebuild: clean all

server: $(SERVER_TARGET)

client: $(CLIENT_TARGET)

agent: $(AGENT_TARGET)

.PHONY: all clean install install-agent rebuild server client agent
