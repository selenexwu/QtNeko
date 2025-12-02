#!/usr/bin/env python3

import json
import signal
import sys
from enum import Enum
from math import atan2, pi, sqrt
from typing import List

from PyQt6.QtCore import (QCommandLineOption, QCommandLineParser, QPoint,
                          QPointF, QRect, QRectF, QSize, Qt, QTimer)
from PyQt6.QtGui import QCursor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget


class Direction(Enum):
    NORTH = 'north'
    NORTHEAST = 'northeast'
    EAST = 'east'
    SOUTHEAST = 'southeast'
    SOUTH = 'south'
    SOUTHWEST = 'southwest'
    WEST = 'west'
    NORTHWEST = 'northwest'

    @staticmethod
    def closestDirection(angle, fourWay = False):
        if fourWay:
            angleMappings = [Direction.EAST, Direction.NORTH, Direction.WEST, Direction.SOUTH]
        else:
            angleMappings = [Direction.EAST, Direction.NORTHEAST, Direction.NORTH, Direction.NORTHWEST, Direction.WEST, Direction.SOUTHWEST, Direction.SOUTH, Direction.SOUTHEAST]
        return angleMappings[round(len(angleMappings) * angle / (pi * 2)) % len(angleMappings)]

def pointMagnitude(point : QPoint) -> float:
    return sqrt(point.x() ** 2 + point.y() ** 2)

def nearestPointInsideF(rect : QRectF, point : QPointF) -> QPointF:
    point.setX(min(point.x(), rect.right()))
    point.setX(max(point.x(), rect.left()))
    point.setY(min(point.y(), rect.bottom()))
    point.setY(max(point.y(), rect.top()))
    return point

def nearestPointInside(rect : QRect, point : QPoint) -> QRect:
    pointf = nearestPointInsideF(QRectF(rect), QPointF(point))
    point = pointf.toPoint()
    return point

def loadSprites(spritesheetFile : str, spriteSize : QSize) -> List[QPixmap]:
    spritesheet = QImage(spritesheetFile)
    sprites = []
    for y in range(0, spritesheet.height(), spriteSize.height()):
        for x in range(0, spritesheet.width(), spriteSize.width()):
            rect = QRect(QPoint(x, y), spriteSize)
            sprite = QPixmap.fromImage(spritesheet.copy(rect))
            sprites.append(sprite)
    return sprites

class Neko(QWidget):
    def __init__(self, settings : dict) -> None:
        super().__init__()

        #Load values from settings
        self.spriteSize = QSize(settings["spriteSizeX"], settings["spriteSizeY"])
        self.targetOffset = QPoint(settings["offsetX"], settings["offsetY"])
        self.speed = settings["speed"]

        #Setup window
        self.setFixedSize(self.spriteSize)
        self.move(QApplication.primaryScreen().geometry().center())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint |
                            Qt.WindowType.WindowTransparentForInput |
                            Qt.WindowType.BypassWindowManagerHint |
                            Qt.WindowType.X11BypassWindowManagerHint |
                            Qt.WindowType.WindowDoesNotAcceptFocus |
                            Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowOpacity(settings["opacity"])

        #Initialize animation variables
        self.spriteIndex : int = 0
        self.animationIndex : int = 0
        self.animationLoops : int = 0
        self.behaviors : dict = settings["behaviors"]
        self.behavior : str = settings["defaultBehavior"]
        self.precisePos : QPointF = QPointF(self.pos())
        self.lastPos = QPointF()
        self.sprites : List[QPixmap] = loadSprites(settings["spritesheet"], self.spriteSize)

        #Begin animation timer
        self.frameTimer = QTimer()
        self.frameTimer.timeout.connect(self.nextFrame)
        self.frameTimer.start(1000 // self.behaviors[self.behavior]["framerate"])

    def selectSpriteArray(self, angle : float):
        direction = Direction.closestDirection(angle).value
        directionFourWay = Direction.closestDirection(angle, fourWay=True).value
        behavior = self.behaviors[self.behavior]
        sprites = behavior["sprites"]

        return sprites.get(direction) or sprites.get(directionFourWay) or sprites["default"]
        
    def transitionTo(self, newBehavior : str):
        self.behavior = newBehavior
        self.frameTimer.start(1000 // self.behaviors[newBehavior]["framerate"])
        self.animationIndex = 0
        self.animationLoops = 0

    def nextFrame(self):
        cursorPos = QCursor.pos() + self.targetOffset
        myPos = self.mapToGlobal(self.mapFromParent(self.pos())) + QPoint(self.spriteSize.width(), self.spriteSize.height()) / 2
        availableGeometry = QApplication.primaryScreen().availableVirtualGeometry()
        availableGeometry.setWidth(availableGeometry.width() - self.spriteSize.height())
        availableGeometry.setHeight(availableGeometry.height() - self.spriteSize.width())

        dirVector : QPoint = cursorPos - myPos
        angle = atan2(-dirVector.y(), dirVector.x()) #negate y because the coordinate system is like that :(
        cursorDistance = pointMagnitude(dirVector)

        behavior : dict = self.behaviors[self.behavior]
        shouldRun = behavior.get("run", False)
        
        spriteArray = self.selectSpriteArray(angle)
        if self.animationIndex >= len(spriteArray):
            self.animationIndex = behavior.get("loopTo", 0)
            self.animationLoops += 1
        self.spriteIndex = spriteArray[self.animationIndex]
        self.animationIndex += 1

        if shouldRun:
            if cursorDistance == 0:
                moveVector = QPointF()
            else:
                moveVector : QPointF = QPointF(dirVector) * self.speed / cursorDistance
                moveVector.setX(min(moveVector.x(), dirVector.x(), key=abs))
                moveVector.setY(min(moveVector.y(), dirVector.y(), key=abs))
            self.precisePos += moveVector
            self.precisePos = nearestPointInsideF(QRectF(availableGeometry), self.precisePos)
            self.move(QPoint(round(self.precisePos.x()), round(self.precisePos.y())))

        conditions = {
            "stopped": self.lastPos == self.precisePos,
            "nearTarget": cursorDistance <= 32,
            "atEdge":   abs(self.pos().x() - availableGeometry.right()) <= 2 or 
                        abs(self.pos().x() - availableGeometry.left()) <= 2 or
                        abs(self.pos().y() - availableGeometry.top()) <= 2 or
                        abs(self.pos().y() - availableGeometry.bottom()) <= 2,
            "loops": self.animationLoops
        }
        transitions = behavior["transitions"]
        
        for transition in transitions:
            doTransition = True
            for conditionName, conditionValue in conditions.items():
                requirement = transition.get(conditionName)
                if requirement is not None:
                    doTransition = doTransition and (conditionValue == requirement)
            if doTransition:
                self.transitionTo(transition["behavior"])
                self.spriteIndex = self.selectSpriteArray(angle)[0]
                break
            
        self.lastPos = QPointF(self.precisePos.x(), self.precisePos.y())
        self.update()

    def paintEvent(self, e):
        pmap : QPixmap = self.sprites[self.spriteIndex]

        painter = QPainter(self)

        # pen = QPen()
        # pen.setColor(Qt.GlobalColor.red)
        # pen.setWidth(0)
        # painter.setPen(pen)

        # brush = QBrush()
        # brush.setColor(Qt.GlobalColor.darkRed)
        # brush.setStyle(Qt.BrushStyle.SolidPattern)
        # painter.setBrush(brush)
        # painter.setBackground(brush)
        # painter.setBackgroundMode(Qt.BGMode.OpaqueMode)
        
        #painter.fillRect(self.rect(), Qt.GlobalColor.black)
        painter.drawPixmap(QRect(QPoint(0, 0), self.spriteSize), pmap)
        painter.end()

app = QApplication(sys.argv)
app.setApplicationName("QtNeko")

#Setup command line parser
parser = QCommandLineParser()
parser.setApplicationDescription("Make an adorable (maybe even Qt) cat follow your mouse around")
parser.addHelpOption()
parser.addVersionOption()

#Setup command line options
opacityOption = QCommandLineOption(["o", "opacity"], "Set the opacity of the neko (from 0 to 1).", "opacity", "1")
parser.addOption(opacityOption)
offsetOption = QCommandLineOption(["offset"], "Offset from the mouse position for the neko to target. Format is 'x,y'.", "offset", "0,0")
parser.addOption(offsetOption)
cageOption = QCommandLineOption("cage", "Draw a window behind the neko.")
parser.addOption(cageOption)
nekofileOption = QCommandLineOption(["f", "nekofile"], "Use a specific nekofile.", "file", "calico.json")
parser.addOption(nekofileOption)

#Parse options
parser.process(app)
try:
    f = open(parser.value(nekofileOption))
    settings = json.load(f)
except Exception as e:
    print("ERROR READING NEKOFILE: " + str(e))
finally:
    f.close()
settings['opacity'] = float(parser.value(opacityOption))
offsetX, offsetY = map(int, parser.value(offsetOption).split(",", 1))
offsetX += settings.get("offsetX", 0)
offsetY += settings.get("offsetY", 0)
settings["offsetX"] = offsetX
settings["offsetY"] = offsetY

if parser.isSet(cageOption):
    window = QWidget()
    window.setFixedSize(500, 500)
    neko = Neko(settings=settings)
    neko.setParent(window)
    neko.move(window.rect().center())
    neko.precisePos = QPointF(neko.pos())

    window.show()
else:
    neko = Neko(settings=settings)
    neko.show()

signal.signal(signal.SIGINT, lambda a, b : app.quit())

sys.exit(app.exec())
