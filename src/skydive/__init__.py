"""Headless WebRTC media transport and typed actions for simulations."""
from .auth import signaler
from .actions import (
    ActionSpace, Batch, CloseReason, Event, InputAccepted, Operation, ProtocolError, RemoteError,
    SessionClosed, SessionCreated, Update, decode_batch, decode_event,
)
from .client import Answer, Client, LifecycleRecord, MediaStats, Offer, Signaler
from .coordinates import Axis, AxisMode, Move, Scroll
from .frame_timing import FrameStamp
from .session import SkydiveSession
from .media import AudioInput, MediaProfile, VideoInput
from .proposals import ComputerAction, computer_actions
from .signaling import SessionSignaler, SignalingError

__all__ = [
    "ActionSpace", "Answer", "AudioInput", "Axis", "AxisMode", "Batch", "Client",
    "CloseReason", "ComputerAction", "Event", "FrameStamp", "InputAccepted", "SkydiveSession",
    "LifecycleRecord", "MediaProfile", "MediaStats", "Move", "Offer", "Operation", "ProtocolError",
    "RemoteError", "Scroll", "SessionClosed", "SessionCreated", "SessionSignaler", "Signaler",
    "SignalingError", "Update", "VideoInput", "computer_actions", "decode_batch", "decode_event", "signaler",
]
